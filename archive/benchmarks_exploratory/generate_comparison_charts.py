"""
Generate cross-implementation comparison charts for all LittleX benchmarks.

Compares: Naive SAM vs New SAM vs Filter Pushdown vs SQLAlchemy
Produces one chart per benchmark, saved to comparison_charts/

Usage:
    python generate_comparison_charts.py
"""

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import os

OUTPUT_DIR = 'comparison_charts'
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Color palette
COLORS = {
    'Naive SAM': '#ef4444',       # red
    'New SAM': '#22c55e',         # green
    'Filter Pushdown': '#3b82f6', # blue
    'SQLAlchemy': '#f59e0b',      # amber
}

def save(fig, name):
    path = os.path.join(OUTPUT_DIR, name)
    fig.savefig(path, dpi=150, bbox_inches='tight')
    plt.close(fig)
    print(f'  Saved: {path}')


# ============================================================
# 1. CORE INDEX EVALUATION — Selectivity Sweep (fan_out=200)
# ============================================================
print('1. Core Index Evaluation — Selectivity Sweep')

selectivities = [50, 20, 10, 5, 2]
naive_on =  [21.139, 8.813, 4.862, 2.742, 1.544]
new_on =    [3.449,  1.616, 1.006, 0.669, 0.470]
fp_on =     [3.547,  1.686, 1.025, 0.702, 0.499]
# SQLAlchemy doesn't vary selectivity at fixed fan-out=200; use the fan_out=200 value
sql_val = 385.666

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

x = np.arange(len(selectivities))
w = 0.2
ax1.bar(x - 1.5*w, naive_on, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax1.bar(x - 0.5*w, new_on, w, label='New SAM', color=COLORS['New SAM'])
ax1.bar(x + 0.5*w, fp_on, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
ax1.axhline(y=sql_val, color=COLORS['SQLAlchemy'], linestyle='--', linewidth=2, label=f'SQLAlchemy ({sql_val:.0f}ms)')
ax1.set_xticks(x)
ax1.set_xticklabels([f'{s}%' for s in selectivities])
ax1.set_xlabel('Selectivity (% target edges)')
ax1.set_ylabel('Latency (ms) — INDEX ON, cold start')
ax1.set_title('Feed Load Latency vs Selectivity\n(fan-out = 200)')
ax1.set_yscale('log')
ax1.legend(fontsize=8)
ax1.grid(True, alpha=0.3, axis='y')

# Speedup chart
naive_sp = [4.33, 9.99, 18.17, 32.64, 57.38]
new_sp =   [26.16, 55.25, 86.87, 133.1, 190.57]
fp_sp =    [25.36, 52.64, 87.93, 126.53, 174.59]

ax2.plot(selectivities, naive_sp, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax2.plot(selectivities, new_sp, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax2.plot(selectivities, fp_sp, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax2.set_xlabel('Selectivity (%)')
ax2.set_ylabel('Speedup (INDEX ON vs OFF)')
ax2.set_title('Index Speedup vs Selectivity\n(fan-out = 200)')
ax2.invert_xaxis()
ax2.legend(fontsize=8)
ax2.grid(True, alpha=0.3)
for xi, n, ns, f in zip(selectivities, naive_sp, new_sp, fp_sp):
    ax2.annotate(f'{ns:.0f}x', (xi, ns), textcoords='offset points', xytext=(8, 5), fontsize=7, color=COLORS['New SAM'])

plt.suptitle('Benchmark 1: Core Topology Index — Selectivity Sweep', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '01_selectivity_sweep.png')


# ============================================================
# 2. CORE INDEX EVALUATION — Fan-out Sweep (~5% selectivity)
# ============================================================
print('2. Core Index Evaluation — Fan-out Sweep')

fan_outs = [50, 100, 200, 400, 500]
naive_on_fan = [0.89, 1.44, 2.742, 5.324, 7.001]
new_on_fan =   [0.429, 0.503, 0.669, 1.006, 1.206]
fp_on_fan =    [0.447, 0.532, 0.702, 1.024, 1.224]
sql_fan = [91.958, 194.255, 385.666, None, 1009.991]  # no 400 data, interpolate
sql_fan[3] = (sql_fan[2] + sql_fan[4]) / 2  # ~698

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

ax1.plot(fan_outs, naive_on_fan, 'o-', color=COLORS['Naive SAM'], label='Naive SAM (ON)', linewidth=2, markersize=8)
ax1.plot(fan_outs, new_on_fan, 's-', color=COLORS['New SAM'], label='New SAM (ON)', linewidth=2, markersize=8)
ax1.plot(fan_outs, fp_on_fan, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown (ON)', linewidth=2, markersize=8)
ax1.plot(fan_outs, sql_fan, 'D--', color=COLORS['SQLAlchemy'], label='SQLAlchemy (no index)', linewidth=2, markersize=8)
ax1.set_xlabel('Fan-out (total edges)')
ax1.set_ylabel('Latency (ms) — cold start')
ax1.set_title('Feed Load Latency vs Fan-out\n(~5% selectivity)')
ax1.set_yscale('log')
ax1.legend(fontsize=8)
ax1.grid(True, alpha=0.3)

# Speedup
naive_sp_fan = [25.08, 31.01, 32.64, 32.77, 32.77]
new_sp_fan =   [51.02, 89.52, 133.1, 178.6, 185.76]
fp_sp_fan =    [48.66, 83.19, 126.53, 173.38, 179.65]

ax2.plot(fan_outs, naive_sp_fan, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax2.plot(fan_outs, new_sp_fan, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax2.plot(fan_outs, fp_sp_fan, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax2.set_xlabel('Fan-out (total edges)')
ax2.set_ylabel('Speedup (INDEX ON vs OFF)')
ax2.set_title('Index Speedup vs Fan-out\n(~5% selectivity)')
ax2.legend(fontsize=8)
ax2.grid(True, alpha=0.3)

plt.suptitle('Benchmark 1: Core Topology Index — Fan-out Sweep', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '02_fanout_sweep.png')


# ============================================================
# 3. USER ARCHETYPE SWEEP (0.5x scale, INDEX ON latency)
# ============================================================
print('3. User Archetype Sweep')

archetypes = ['Lurker', 'Celebrity', 'Power User', 'Bot/Spammer', 'Channel Admin']

# INDEX ON latency at 0.5x scale (skip Lurker 0.5x which is cached)
naive_arch = [60.69, 55.379, 22.208, 54.639, 12.014]   # 0.1x Lurker, rest 0.5x
new_arch =   [35.882, 9.718, 4.326, 10.482, 2.723]
fp_arch =    [36.765, 10.459, 4.581, 10.045, 2.805]
sql_arch =   [92.009, 196.941, 376.457, 1105.267, 291.431]

# Use 0.1x for Lurker (0.5x is cached), 0.5x for everything else
labels = ['Lurker\n(0.1x)', 'Celebrity\n(0.5x)', 'Power User\n(0.5x)', 'Bot/Spammer\n(0.5x)', 'Channel Admin\n(0.5x)']

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

x = np.arange(len(archetypes))
w = 0.2
ax1.bar(x - 1.5*w, naive_arch, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax1.bar(x - 0.5*w, new_arch, w, label='New SAM', color=COLORS['New SAM'])
ax1.bar(x + 0.5*w, fp_arch, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
ax1.bar(x + 1.5*w, sql_arch, w, label='SQLAlchemy', color=COLORS['SQLAlchemy'])
ax1.set_xticks(x)
ax1.set_xticklabels(labels, fontsize=8)
ax1.set_ylabel('Latency (ms) — INDEX ON / cold start')
ax1.set_title('Feed Load Latency by User Archetype')
ax1.set_yscale('log')
ax1.legend(fontsize=8)
ax1.grid(True, alpha=0.3, axis='y')

# Speedup (INDEX ON vs OFF)
naive_sp_arch = [1.98, 2.10, 2.22, 2.13, 2.98]
new_sp_arch =   [3.30, 12.20, 11.44, 11.04, 13.08]
fp_sp_arch =    [3.14, 11.25, 10.90, 11.52, 12.54]

ax2.bar(x - w, naive_sp_arch, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax2.bar(x,     new_sp_arch, w, label='New SAM', color=COLORS['New SAM'])
ax2.bar(x + w, fp_sp_arch, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
ax2.set_xticks(x)
ax2.set_xticklabels(labels, fontsize=8)
ax2.set_ylabel('Speedup (INDEX ON vs OFF)')
ax2.set_title('Index Speedup by User Archetype')
ax2.legend(fontsize=8)
ax2.grid(True, alpha=0.3, axis='y')
for i in range(len(archetypes)):
    ax2.text(i, new_sp_arch[i] + 0.3, f'{new_sp_arch[i]:.1f}x', ha='center', fontsize=7, fontweight='bold', color=COLORS['New SAM'])

plt.suptitle('Benchmark 2: User Archetype Sweep', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '03_archetype_sweep.png')


# ============================================================
# 4. CONCURRENT LOAD TEST — Throughput
# ============================================================
print('4. Concurrent Load Test')

concurrency = [1, 5, 10, 20]

# Read-only throughput
naive_tp = [12.1, 12.3, 12.6, 12.5]
new_tp =   [12.2, 12.3, 12.3, 12.4]
fp_tp =    [11.8, 11.8, 11.9, 12.0]
sql_tp =   [43.7, 45.3, 45.4, 45.2]

# Read-only p50
naive_p50 = [82.3, 405.7, 793.8, 1595.4]
new_p50 =   [82.0, 405.7, 815.7, 1619.6]
fp_p50 =    [84.1, 422.4, 837.6, 1665.0]
sql_p50 =   [22.8, 110.0, 219.6, 443.4]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

ax1.plot(concurrency, naive_tp, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax1.plot(concurrency, new_tp, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax1.plot(concurrency, fp_tp, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax1.plot(concurrency, sql_tp, 'D-', color=COLORS['SQLAlchemy'], label='SQLAlchemy', linewidth=2, markersize=8)
ax1.set_xlabel('Concurrent Users')
ax1.set_ylabel('Throughput (req/s)')
ax1.set_title('Read-Only Throughput vs Concurrency')
ax1.legend(fontsize=8)
ax1.grid(True, alpha=0.3)
ax1.set_ylim(0, 55)

ax2.plot(concurrency, naive_p50, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax2.plot(concurrency, new_p50, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax2.plot(concurrency, fp_p50, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax2.plot(concurrency, sql_p50, 'D-', color=COLORS['SQLAlchemy'], label='SQLAlchemy', linewidth=2, markersize=8)
ax2.set_xlabel('Concurrent Users')
ax2.set_ylabel('p50 Latency (ms)')
ax2.set_title('Read-Only p50 Latency vs Concurrency')
ax2.legend(fontsize=8)
ax2.grid(True, alpha=0.3)

plt.suptitle('Benchmark 3: Concurrent Load Test (Read-Only)', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '04_concurrent_readonly.png')


# ---- Mixed mode ----
print('   4b. Mixed mode')

naive_tp_m = [11.8, 11.4, 11.0, 10.6]
new_tp_m =   [11.9, 11.3, 11.0, 10.2]
fp_tp_m =    [11.5, 11.2, 10.3, 10.0]
sql_tp_m =   [46.4, 45.1, 42.6, 40.6]

naive_p50_m = [84.4, 437.2, 908.8, 1908.0]
new_p50_m =   [84.5, 440.2, 904.5, 1914.7]
fp_p50_m =    [86.0, 447.0, 962.1, 1990.0]
sql_p50_m =   [23.0, 110.3, 233.1, 484.1]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

ax1.plot(concurrency, naive_tp_m, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax1.plot(concurrency, new_tp_m, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax1.plot(concurrency, fp_tp_m, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax1.plot(concurrency, sql_tp_m, 'D-', color=COLORS['SQLAlchemy'], label='SQLAlchemy', linewidth=2, markersize=8)
ax1.set_xlabel('Concurrent Users')
ax1.set_ylabel('Throughput (req/s)')
ax1.set_title('Mixed 80/20 Throughput vs Concurrency')
ax1.legend(fontsize=8)
ax1.grid(True, alpha=0.3)
ax1.set_ylim(0, 55)

ax2.plot(concurrency, naive_p50_m, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax2.plot(concurrency, new_p50_m, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax2.plot(concurrency, fp_p50_m, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax2.plot(concurrency, sql_p50_m, 'D-', color=COLORS['SQLAlchemy'], label='SQLAlchemy', linewidth=2, markersize=8)
ax2.set_xlabel('Concurrent Users')
ax2.set_ylabel('p50 Latency (ms)')
ax2.set_title('Mixed 80/20 p50 Latency vs Concurrency')
ax2.legend(fontsize=8)
ax2.grid(True, alpha=0.3)

plt.suptitle('Benchmark 3: Concurrent Load Test (Mixed 80/20)', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '05_concurrent_mixed.png')


# ============================================================
# 5. WRITE-THEN-READ LATENCY
# ============================================================
print('5. Write-Then-Read Latency')

scenarios = ['S1: Self\n(warm)', 'S2: Self\n(cold)', 'S3: Cross\n(warm)', 'S4: Cross\n(cold)', 'S5: Follow\nthen read']
# Write latency (median)
naive_w = [13.3, 6.5, 8.3, 9.8, 8.3]
new_w =   [106.7, 6.2, 8.6, 8.9, 8.1]
fp_w =    [14.5, 6.6, 8.3, 9.4, 9.2]
sql_w =   [14.7, None, 15.4, None, 16.3]  # SQLAlchemy only has S1, S2(cross), S3(follow)

# Read latency (median)
naive_r = [12.6, 8.5, 7.6, 14.0, 14.6]
new_r =   [105.4, 6.5, 7.9, 10.2, 10.5]
fp_r =    [13.4, 6.8, 8.0, 10.8, 11.1]
sql_r =   [13.2, None, 15.9, None, 23.5]

# Visibility
naive_vis = [100, 100, 100, 100, 0]
new_vis =   [100, 100, 100, 100, 0]
fp_vis =    [100, 100, 100, 100, 0]
sql_vis =   [100, None, 100, None, 100]

fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(20, 6))

x = np.arange(len(scenarios))
w = 0.2

# Write latency
ax1.bar(x - 1.5*w, naive_w, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax1.bar(x - 0.5*w, new_w, w, label='New SAM', color=COLORS['New SAM'])
ax1.bar(x + 0.5*w, fp_w, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
# SQLAlchemy partial data
sql_w_plot = [v if v else 0 for v in sql_w]
sql_x = [i for i, v in enumerate(sql_w) if v is not None]
sql_v = [v for v in sql_w if v is not None]
ax1.bar([i + 1.5*w for i in sql_x], sql_v, w, label='SQLAlchemy', color=COLORS['SQLAlchemy'])
ax1.set_xticks(x)
ax1.set_xticklabels(scenarios, fontsize=7)
ax1.set_ylabel('Write Latency (ms)')
ax1.set_title('Write Latency')
ax1.legend(fontsize=7)
ax1.grid(True, alpha=0.3, axis='y')

# Read latency
ax2.bar(x - 1.5*w, naive_r, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax2.bar(x - 0.5*w, new_r, w, label='New SAM', color=COLORS['New SAM'])
ax2.bar(x + 0.5*w, fp_r, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
sql_r_x = [i for i, v in enumerate(sql_r) if v is not None]
sql_r_v = [v for v in sql_r if v is not None]
ax2.bar([i + 1.5*w for i in sql_r_x], sql_r_v, w, label='SQLAlchemy', color=COLORS['SQLAlchemy'])
ax2.set_xticks(x)
ax2.set_xticklabels(scenarios, fontsize=7)
ax2.set_ylabel('Read Latency (ms)')
ax2.set_title('Read Latency')
ax2.legend(fontsize=7)
ax2.grid(True, alpha=0.3, axis='y')

# Visibility
vis_data = {
    'Naive SAM': naive_vis,
    'New SAM': new_vis,
    'Filter Pushdown': fp_vis,
}
# Only show S5 visibility comparison (the interesting case)
s5_labels = ['Naive SAM', 'New SAM', 'Filter Pushdown', 'SQLAlchemy']
s5_vals = [0, 0, 0, 100]
s5_colors = [COLORS[l] for l in s5_labels]
bars = ax3.bar(s5_labels, s5_vals, color=s5_colors)
ax3.set_ylabel('Visibility (%)')
ax3.set_title('S5: Follow-Then-Read Visibility')
ax3.set_ylim(0, 120)
ax3.grid(True, alpha=0.3, axis='y')
for bar, val in zip(bars, s5_vals):
    ax3.text(bar.get_x() + bar.get_width()/2, val + 3, f'{val}%',
             ha='center', fontsize=11, fontweight='bold')

plt.suptitle('Benchmark 4: Write-Then-Read Latency & Visibility', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '06_write_read.png')


# ============================================================
# 6. GRAPH OPERATIONS BEYOND FEED
# ============================================================
print('6. Graph Operations')

# get_profile cold (50, 200, 500 followers)
fig, axes = plt.subplots(2, 3, figsize=(20, 12))

# get_profile
followers = [50, 200, 500]
naive_gp = [11.8, 11.9, 12.0]
new_gp =   [8.5, 8.4, 8.3]
fp_gp =    [9.0, 8.5, 8.9]
sql_gp =   [24.6, 65.9, 175.2]

ax = axes[0, 0]
ax.plot(followers, naive_gp, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax.plot(followers, new_gp, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax.plot(followers, fp_gp, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax.plot(followers, sql_gp, 'D-', color=COLORS['SQLAlchemy'], label='SQLAlchemy', linewidth=2, markersize=8)
ax.set_xlabel('Followers')
ax.set_ylabel('Cold Latency (ms)')
ax.set_title('get_profile')
ax.legend(fontsize=8)
ax.grid(True, alpha=0.3)

# get_trending
tweets = [100, 500, 1000]
naive_gt = [24.2, 24.0, 23.6]
new_gt =   [15.7, 15.7, 15.8]
fp_gt =    [15.8, 15.7, 15.9]

ax = axes[0, 1]
ax.plot(tweets, naive_gt, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax.plot(tweets, new_gt, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax.plot(tweets, fp_gt, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax.set_xlabel('Total Tweets')
ax.set_ylabel('Cold Latency (ms)')
ax.set_title('get_trending')
ax.legend(fontsize=8)
ax.grid(True, alpha=0.3)

# get_channels
channels = [10, 50]
naive_gc = [16.6, 97.4]
new_gc =   [12.4, 50.2]
fp_gc =    [12.5, 51.5]

ax = axes[0, 2]
x = np.arange(len(channels))
w = 0.25
ax.bar(x - w*1.5, naive_gc, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax.bar(x - w*0.5, new_gc, w, label='New SAM', color=COLORS['New SAM'])
ax.bar(x + w*0.5, fp_gc, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
ax.set_xticks(x)
ax.set_xticklabels([f'{c} ch' for c in channels])
ax.set_ylabel('Cold Latency (ms)')
ax.set_title('get_channels')
ax.legend(fontsize=7)
ax.grid(True, alpha=0.3, axis='y')

# get_channel_detail
naive_gcd = [15.5, 53.1]
new_gcd =   [12.8, 40.6]
fp_gcd =    [12.6, 42.9]

ax = axes[1, 0]
x = np.arange(len(channels))
ax.bar(x - w*1.5, naive_gcd, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax.bar(x - w*0.5, new_gcd, w, label='New SAM', color=COLORS['New SAM'])
ax.bar(x + w*0.5, fp_gcd, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
ax.set_xticks(x)
ax.set_xticklabels([f'{c} ch' for c in channels])
ax.set_ylabel('Cold Latency (ms)')
ax.set_title('get_channel_detail')
ax.legend(fontsize=7)
ax.grid(True, alpha=0.3, axis='y')

# delete_tweet
del_labels = ['Regular\n(50 tweets)', 'Channel\n(20ch x 10tw)']
naive_del = [27.0, 110.2]
new_del =   [17.0, 66.2]
fp_del =    [19.7, 68.9]

ax = axes[1, 1]
x = np.arange(len(del_labels))
w = 0.18
ax.bar(x - w*1.5, naive_del, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax.bar(x - w*0.5, new_del, w, label='New SAM', color=COLORS['New SAM'])
ax.bar(x + w*0.5, fp_del, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
ax.bar(x[:1] + w*1.5, [167.2], w, label='SQLAlchemy', color=COLORS['SQLAlchemy'])
ax.set_xticks(x)
ax.set_xticklabels(del_labels, fontsize=8)
ax.set_ylabel('Latency (ms)')
ax.set_title('delete_tweet')
ax.legend(fontsize=7)
ax.grid(True, alpha=0.3, axis='y')

# Summary bar — improvement vs Naive SAM (cold start)
ops = ['get_profile\n(500)', 'get_trending\n(1000)', 'get_channels\n(50)', 'get_ch_detail\n(50)', 'delete\n(regular)', 'delete\n(channel)']
new_impr = [
    (1 - 8.3/12.0) * 100,   # get_profile
    (1 - 15.8/23.6) * 100,  # get_trending
    (1 - 50.2/97.4) * 100,  # get_channels
    (1 - 40.6/53.1) * 100,  # get_channel_detail
    (1 - 17.0/27.0) * 100,  # delete regular
    (1 - 66.2/110.2) * 100, # delete channel
]
fp_impr = [
    (1 - 8.9/12.0) * 100,
    (1 - 15.9/23.6) * 100,
    (1 - 51.5/97.4) * 100,
    (1 - 42.9/53.1) * 100,
    (1 - 19.7/27.0) * 100,
    (1 - 68.9/110.2) * 100,
]

ax = axes[1, 2]
y = np.arange(len(ops))
h = 0.35
ax.barh(y - h/2, new_impr, h, label='New SAM', color=COLORS['New SAM'], alpha=0.8)
ax.barh(y + h/2, fp_impr, h, label='Filter Pushdown', color=COLORS['Filter Pushdown'], alpha=0.8)
ax.set_yticks(y)
ax.set_yticklabels(ops, fontsize=8)
ax.set_xlabel('Improvement vs Naive SAM (%)')
ax.set_title('New SAM & Filter Pushdown\nvs Naive SAM (Cold Start)')
ax.legend(fontsize=8)
ax.grid(True, alpha=0.3, axis='x')
for i, (nv, fv) in enumerate(zip(new_impr, fp_impr)):
    ax.text(max(nv, fv) + 1, i, f'{nv:.0f}% / {fv:.0f}%', va='center', fontsize=7, fontweight='bold')

plt.suptitle('Benchmark 5: Graph Operations Beyond Feed', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '07_graph_ops.png')


# ============================================================
# 7. SEARCH QUERY SELECTIVITY
# ============================================================
print('7. Search Query Selectivity')

queries = ['(none)', 'tweet', '#common', '#moderate', '#uncommon', '#rare', '#nonexist']
naive_search = [160.9, 161.6, 160.3, 160.0, 159.7, 160.2, 160.5]
new_search =   [160.6, 161.1, 159.2, 158.3, 157.1, 158.8, 157.4]
fp_search =    [191.0, 178.0, 175.2, 174.6, 174.0, 174.4, 175.5]
sql_search =   [161.2, 162.6, 95.4, 42.1, 22.7, 16.5, 15.6]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

x = np.arange(len(queries))
ax1.plot(x, naive_search, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax1.plot(x, new_search, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax1.plot(x, fp_search, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax1.plot(x, sql_search, 'D-', color=COLORS['SQLAlchemy'], label='SQLAlchemy', linewidth=2, markersize=8)
ax1.set_xticks(x)
ax1.set_xticklabels(queries, fontsize=8, rotation=20, ha='right')
ax1.set_ylabel('Latency (ms)')
ax1.set_title('Search Latency by Query Selectivity')
ax1.legend(fontsize=8)
ax1.grid(True, alpha=0.3)

# Highlight the gap: Jac flat vs SQLAlchemy scales
ax2.fill_between(x, [160]*len(x), [162]*len(x), alpha=0.3, color=COLORS['Naive SAM'], label='Jac range (all impls)')
ax2.plot(x, sql_search, 'D-', color=COLORS['SQLAlchemy'], label='SQLAlchemy', linewidth=2, markersize=8)
ax2.set_xticks(x)
ax2.set_xticklabels(queries, fontsize=8, rotation=20, ha='right')
ax2.set_ylabel('Latency (ms)')
ax2.set_title('The Composition Gap\nJac: post-traversal filter vs SQLAlchemy: DB-level filter')
ax2.legend(fontsize=8)
ax2.grid(True, alpha=0.3)
ax2.annotate('SQLAlchemy pushes filter\nto DB: 161ms → 16ms', xy=(5, 16.5), xytext=(3, 80),
            arrowprops=dict(arrowstyle='->', color=COLORS['SQLAlchemy']),
            fontsize=9, color=COLORS['SQLAlchemy'], fontweight='bold')
ax2.annotate('All Jac impls: flat\n~160ms regardless', xy=(3, 160), xytext=(0.5, 120),
            arrowprops=dict(arrowstyle='->', color=COLORS['Naive SAM']),
            fontsize=9, color=COLORS['Naive SAM'], fontweight='bold')

plt.suptitle('Benchmark 6: Search Query Selectivity', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '08_search_selectivity.png')


# ============================================================
# 8. CACHE BEHAVIOR
# ============================================================
print('8. Cache Behavior')

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))

# Partial warmth
cache_states = ['Cold', 'Partial\n(50% overlap)', 'Warm']
naive_cache = [2.9, 3.2, 2.3]
new_cache =   [75.2, 87.2, 52.4]
fp_cache =    [77.0, 94.5, 61.6]

x = np.arange(len(cache_states))
w = 0.25
ax1.bar(x - w, naive_cache, w, label='Naive SAM', color=COLORS['Naive SAM'])
ax1.bar(x, new_cache, w, label='New SAM', color=COLORS['New SAM'])
ax1.bar(x + w, fp_cache, w, label='Filter Pushdown', color=COLORS['Filter Pushdown'])
ax1.set_xticks(x)
ax1.set_xticklabels(cache_states)
ax1.set_ylabel('Latency (ms)')
ax1.set_title('Partial Cache Warmth\n(No shared benefit in any impl)')
ax1.legend(fontsize=8)
ax1.grid(True, alpha=0.3, axis='y')

# Temporal locality
wait_times = [0, 1, 5, 10]
naive_temp = [2.3, 4.2, 3.9, 4.2]
new_temp =   [51.9, 54.7, 61.4, 56.5]
fp_temp =    [54.1, 57.6, 60.6, 59.5]
sql_temp =   [77.7, 81.2, 86.7, 80.9]

ax2.plot(wait_times, naive_temp, 'o-', color=COLORS['Naive SAM'], label='Naive SAM', linewidth=2, markersize=8)
ax2.plot(wait_times, new_temp, 's-', color=COLORS['New SAM'], label='New SAM', linewidth=2, markersize=8)
ax2.plot(wait_times, fp_temp, '^-', color=COLORS['Filter Pushdown'], label='Filter Pushdown', linewidth=2, markersize=8)
ax2.plot(wait_times, sql_temp, 'D-', color=COLORS['SQLAlchemy'], label='SQLAlchemy', linewidth=2, markersize=8)
ax2.set_xlabel('Wait Time (seconds)')
ax2.set_ylabel('Latency (ms)')
ax2.set_title('Temporal Locality\n(Cache decay over idle time)')
ax2.legend(fontsize=8)
ax2.grid(True, alpha=0.3)

plt.suptitle('Benchmark 7: Cache Behavior', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '09_cache_behavior.png')


# ============================================================
# 9. EXTREME CASE — 500 fan-out, 1% selectivity
# ============================================================
print('9. Extreme Case Summary')

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

impls = ['Naive SAM', 'New SAM', 'Filter\nPushdown', 'SQLAlchemy']
extreme_on = [2.503, 0.493, 0.531, 1009.991]
extreme_sp = [89.8, 439.76, 416.26, 1.0]

colors_list = [COLORS['Naive SAM'], COLORS['New SAM'], COLORS['Filter Pushdown'], COLORS['SQLAlchemy']]
bars = ax1.bar(impls, extreme_on, color=colors_list)
ax1.set_ylabel('Latency (ms) — INDEX ON')
ax1.set_title('500 Fan-out, 1% Selectivity\n(Best case for topology index)')
ax1.set_yscale('log')
ax1.grid(True, alpha=0.3, axis='y')
for bar, v in zip(bars, extreme_on):
    ax1.text(bar.get_x() + bar.get_width()/2, v * 1.3, f'{v:.1f}ms',
             ha='center', fontsize=10, fontweight='bold')

bars2 = ax2.bar(impls[:3], extreme_sp[:3], color=colors_list[:3])
ax2.set_ylabel('Speedup (INDEX ON vs OFF)')
ax2.set_title('Speedup at Extreme Case\n(500 fan-out, 1% selectivity)')
ax2.grid(True, alpha=0.3, axis='y')
for bar, v in zip(bars2, extreme_sp[:3]):
    ax2.text(bar.get_x() + bar.get_width()/2, v + 10, f'{v:.0f}x',
             ha='center', fontsize=11, fontweight='bold')

plt.suptitle('Extreme Case: Maximum Index Benefit', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '10_extreme_case.png')


# ============================================================
# 10. OVERALL SCORECARD HEATMAP
# ============================================================
print('10. Overall Scorecard')

fig, ax = plt.subplots(figsize=(14, 8))

dimensions = [
    'Feed speedup (best)',
    'Feed latency @ 5% sel\n(200 fan-out, ms)',
    'Archetype avg speedup',
    'Throughput (req/s)',
    'p50 @ 20 concurrent (ms)',
    'Write latency warm (ms)',
    'Follow-read visibility (%)',
    'Search #rare (ms)',
]

# Normalize to "lower is better" or "higher is better" for color coding
# Raw values for display
naive_vals = ['89.8x',  '2.7',   '2.1x',  '12.1', '1595', '13.3', '0%',   '160']
new_vals =   ['440x',   '0.67',  '10.5x', '12.2', '1620', '107',  '0%',   '159']
fp_vals =    ['416x',   '0.70',  '10.0x', '11.8', '1665', '14.5', '0%',   '174']
sql_vals =   ['1x',     '386',   '1x',    '45.2', '443',  '14.7', '100%', '16.5']

# Who wins each dimension
winners = ['New SAM', 'New SAM', 'New SAM', 'SQLAlchemy', 'SQLAlchemy', 'Naive SAM', 'SQLAlchemy', 'SQLAlchemy']

cell_text = list(zip(naive_vals, new_vals, fp_vals, sql_vals))
col_labels = ['Naive SAM', 'New SAM', 'Filter Pushdown', 'SQLAlchemy']

table = ax.table(cellText=cell_text, rowLabels=dimensions, colLabels=col_labels,
                 cellLoc='center', loc='center')
table.auto_set_font_size(False)
table.set_fontsize(10)
table.scale(1, 1.8)

# Color the winner cells
col_map = {'Naive SAM': 0, 'New SAM': 1, 'Filter Pushdown': 2, 'SQLAlchemy': 3}
for row_idx, winner in enumerate(winners):
    col_idx = col_map[winner]
    cell = table[row_idx + 1, col_idx]
    cell.set_facecolor('#bbf7d0')  # light green
    cell.set_text_props(fontweight='bold')

# Color headers
for col_idx, label in enumerate(col_labels):
    cell = table[0, col_idx]
    cell.set_facecolor(COLORS[label])
    cell.set_text_props(color='white', fontweight='bold')

ax.set_title('Overall Scorecard: All Implementations Compared\n(green = winner per dimension)',
             fontsize=14, fontweight='bold', pad=20)
ax.axis('off')

plt.tight_layout()
save(fig, '11_scorecard.png')


# ============================================================
# 11. SQLAlchemy FILTER PUSHDOWN OPERATIONS
# ============================================================
print('11. SQLAlchemy Filter Pushdown Operations')

fig, axes = plt.subplots(1, 3, figsize=(18, 6))

# follow_user
follow_n = [50, 200]
follow_ms = [19.9, 60.4]
ax = axes[0]
ax.plot(follow_n, follow_ms, 'D-', color=COLORS['SQLAlchemy'], linewidth=2, markersize=10)
ax.set_xlabel('Number of Users')
ax.set_ylabel('Median Latency (ms)')
ax.set_title('follow_user\n(global profile lookup by ID)')
ax.grid(True, alpha=0.3)
for xi, yi in zip(follow_n, follow_ms):
    ax.annotate(f'{yi:.1f}ms', (xi, yi), textcoords='offset points', xytext=(0, 12), ha='center', fontsize=10, fontweight='bold')

# like_tweet
like_n = [250, 1000]
like_ms = [75.1, 112.8]
ax = axes[1]
ax.plot(like_n, like_ms, 'D-', color=COLORS['SQLAlchemy'], linewidth=2, markersize=10)
ax.set_xlabel('Number of Tweets')
ax.set_ylabel('Median Latency (ms)')
ax.set_title('like_tweet\n(global tweet lookup by ID)')
ax.grid(True, alpha=0.3)
for xi, yi in zip(like_n, like_ms):
    ax.annotate(f'{yi:.1f}ms', (xi, yi), textcoords='offset points', xytext=(0, 12), ha='center', fontsize=10, fontweight='bold')

# delete_tweet
del_n = [50, 200, 500]
del_ms = [113.8, 112.5, 114.1]
ax = axes[2]
ax.plot(del_n, del_ms, 'D-', color=COLORS['SQLAlchemy'], linewidth=2, markersize=10)
ax.set_xlabel('Number of Tweets')
ax.set_ylabel('Median Latency (ms)')
ax.set_title('delete_tweet\n(targeted lookup by ID — O(1) PK)')
ax.grid(True, alpha=0.3)
ax.set_ylim(100, 125)
for xi, yi in zip(del_n, del_ms):
    ax.annotate(f'{yi:.1f}ms', (xi, yi), textcoords='offset points', xytext=(0, 12), ha='center', fontsize=10, fontweight='bold')

plt.suptitle('SQLAlchemy: Filter Pushdown Operations (Attribute Lookups)', fontsize=14, fontweight='bold')
plt.tight_layout()
save(fig, '12_sqlalchemy_filter_pushdown.png')


print(f'\nAll charts saved to {OUTPUT_DIR}/')
print(f'Total: {len(os.listdir(OUTPUT_DIR))} files')
