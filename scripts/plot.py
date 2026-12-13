#!/usr/bin/env python3
"""Deterministic publication-grade scientific plotting pipeline.

Loads tabular data (CSV/TSV or a SQLite table), builds a field dictionary,
cleans with logged rules, computes group statistics and pairwise
significance, selects an appropriate chart, renders it with a
colorblind-safe, grayscale-legible publication style and full annotation
(axis labels + units, error-bar definition, significance markers, sample
size, legend), and exports vector PDF + 300 dpi PNG. A self-contained
caption and a structured provenance payload are written alongside.

Every visual element is computed from the actual data; nothing is
fabricated. Exit codes: 0 ok; 2 partial; 3 bad input; 4 missing dependency.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
import sys

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch

try:
    from scipy import stats as _st
    HAS_SCIPY = True
except Exception:  # pragma: no cover
    _st = None
    HAS_SCIPY = False

# Colorblind-safe palette (Okabe-Ito), also distinguishable in grayscale by
# lightness ordering; markers/linestyles add a second redundant channel.
OKABE_ITO = ["#0072B2", "#E69F00", "#009E73", "#CC79A7",
             "#56B4E9", "#D55E00", "#F0E442", "#000000"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
LINESTYLES = ["-", "--", "-.", ":", "-", "--", "-.", ":"]

DATA_EXT = (".csv", ".tsv", ".txt", ".data", ".dat", ".table")
DB_EXT = (".sqlite", ".sqlite3", ".db")


def log(m):
    sys.stderr.write(f"[plot] {m}\n")


def json_dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=_default)


def _default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


# --------------------------------------------------------------------------
# 1. Input loading and field dictionary
# --------------------------------------------------------------------------

def detect_inputs(root):
    data, dbs = [], []
    if not os.path.isdir(root):
        return data, dbs
    for dirpath, _d, files in os.walk(root):
        for fn in files:
            low = fn.lower()
            p = os.path.join(dirpath, fn)
            if any(low.endswith(e) for e in DATA_EXT):
                data.append(p)
            elif any(low.endswith(e) for e in DB_EXT):
                dbs.append(p)
    return sorted(data), sorted(dbs)


def list_tables(db_path):
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cur = con.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        names = [r[0] for r in cur.fetchall()]
        con.close()
        return names
    except Exception as e:  # noqa: BLE001
        log(f"sqlite list_tables failed: {e}")
        return []


def load_data(path, table=None):
    low = path.lower()
    meta = {"path": path, "format": None, "table": None,
            "encoding": None, "separator": None}
    if any(low.endswith(e) for e in DB_EXT):
        tables = list_tables(path)
        if not tables:
            raise ValueError(f"no tables in {path}")
        meta["format"] = "sqlite"
        meta["table"] = table or tables[0]
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            df = pd.read_sql_query(f'SELECT * FROM "{meta["table"]}"', con)
        finally:
            con.close()
        return df, meta
    meta["format"] = "text"
    last_err = None
    for enc in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
        for sep in (",", "\t", ";"):
            try:
                df = pd.read_csv(path, encoding=enc, sep=sep)
                meta["encoding"] = enc
                meta["separator"] = sep
                return df, meta
            except Exception as e:  # noqa: BLE001
                last_err = e
                continue
    raise ValueError(f"could not parse {path}: {last_err}")


def infer_role(series, n_rows):
    name = str(series.name).lower()
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_numeric_dtype(series):
        n_unique = series.nunique(dropna=True)
        if n_rows > 0 and n_unique == n_rows and any(
                k in name for k in ("id", "index", "编号", "序号")):
            return "id"
        if n_unique <= 10 and n_unique / max(n_rows, 1) <= 0.1:
            return "categorical"
        return "numeric"
    n_unique = series.nunique(dropna=True)
    return "categorical" if n_unique <= 20 else "text"


def field_dictionary(df):
    n_rows = len(df)
    out = []
    for col in df.columns:
        s = df[col]
        n_missing = int(s.isna().sum())
        role = infer_role(s, n_rows)
        rec = {"name": str(col), "dtype": str(s.dtype), "role": role,
               "n_missing": n_missing,
               "missing_pct": round(100.0 * n_missing / max(n_rows, 1), 3),
               "n_unique": int(s.nunique(dropna=True))}
        if role == "numeric":
            vals = pd.to_numeric(s, errors="coerce").dropna()
            rec["summary"] = {"count": int(len(vals)),
                              "mean": round(float(vals.mean()), 6) if len(vals) else None,
                              "std": round(float(vals.std(ddof=1)), 6) if len(vals) > 1 else None,
                              "min": round(float(vals.min()), 6) if len(vals) else None,
                              "median": round(float(vals.median()), 6) if len(vals) else None,
                              "max": round(float(vals.max()), 6) if len(vals) else None}
        elif role == "categorical":
            rec["summary"] = {"counts": [{"value": _default(k), "count": int(v)}
                                         for k, v in s.value_counts(dropna=True).head(12).items()]}
        out.append(rec)
    return out


# --------------------------------------------------------------------------
# 2. Cleaning with logged rules
# --------------------------------------------------------------------------

def clean(df, drop_missing=False, drop_outliers=False):
    changes = []
    n0 = len(df)
    dup = df.duplicated(keep="first")
    n_dup = int(dup.sum())
    if n_dup:
        df = df.loc[~dup].reset_index(drop=True)
        changes.append({"step": "deduplicate",
                        "rule": "drop exact duplicates (all columns), keep first",
                        "rows_before": n0, "rows_after": len(df),
                        "rows_removed": n_dup})
    missing = {str(c): int(df[c].isna().sum()) for c in df.columns}
    if drop_missing:
        df2 = df.dropna()
        if len(df2) < len(df):
            changes.append({"step": "drop_missing",
                            "rule": "drop rows with any missing value",
                            "rows_before": len(df), "rows_after": len(df2),
                            "rows_removed": len(df) - len(df2),
                            "columns_with_missing": missing})
            df = df2.reset_index(drop=True)
    else:
        changes.append({"step": "missing_report",
                        "rule": "missing reported, not imputed; plots use available data",
                        "rows_removed": 0, "columns_with_missing": missing})
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    outliers = {}
    for c in numeric:
        vals = pd.to_numeric(df[c], errors="coerce").dropna()
        if len(vals) < 4:
            continue
        q1, q3 = float(vals.quantile(0.25)), float(vals.quantile(0.75))
        iqr = q3 - q1
        if iqr <= 0:
            continue
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        n_out = int(((vals < lo) | (vals > hi)).sum())
        if n_out:
            outliers[str(c)] = {"rule": "IQR 1.5x", "lower": round(lo, 6),
                                "upper": round(hi, 6), "n_outliers": n_out}
    if outliers:
        changes.append({"step": "outlier_flag",
                        "rule": "outliers flagged (IQR 1.5x), retained by default",
                        "rows_removed": 0, "outliers": outliers})
    return df, changes


# --------------------------------------------------------------------------
# 3. Statistics for annotation
# --------------------------------------------------------------------------

def _sd(vals):
    if len(vals) < 2:
        return float("nan")
    return float(np.std(vals, ddof=1))


def _ci95(vals):
    n = len(vals)
    if n < 2:
        return float("nan")
    if HAS_SCIPY and n >= 2:
        se = _sd(vals) / math.sqrt(n)
        t = _st.t.ppf(0.975, n - 1)
        return float(t * se)
    return 1.96 * _sd(vals) / math.sqrt(n)


def group_summary(df, group_col, y_col, error_bar="sd"):
    groups = [g for g in df[group_col].dropna().unique()]
    groups = sorted(groups, key=str)
    out = []
    for g in groups:
        vals = pd.to_numeric(df.loc[df[group_col] == g, y_col],
                             errors="coerce").dropna().to_numpy()
        n = len(vals)
        mean = float(vals.mean()) if n else None
        sd = _sd(vals) if n else None
        se = sd / math.sqrt(n) if n and sd is not None else None
        ci = _ci95(vals) if n else None
        err = {"sd": sd, "se": se, "ci": ci, "none": None}.get(error_bar, sd)
        out.append({"group": _default(g), "n": n, "mean": mean, "sd": sd,
                    "se": se, "ci95": ci, "error": err,
                    "error_bar": error_bar})
    return out


def _holm(pvals):
    pvals = [float(p) for p in pvals]
    n = len(pvals)
    if n == 0:
        return []
    idx = sorted(range(n), key=lambda i: pvals[i])
    adj = [0.0] * n
    prev = 0.0
    for rank, i in enumerate(idx):
        val = max(prev, min(1.0, pvals[i] * (n - rank)))
        adj[i] = val
        prev = val
    return adj


def group_significance(df, group_col, y_col):
    if not HAS_SCIPY:
        return {"status": "no_scipy", "pairs": []}
    groups = [g for g in df[group_col].dropna().unique()]
    groups = sorted(groups, key=str)
    samples = [pd.to_numeric(df.loc[df[group_col] == g, y_col],
                             errors="coerce").dropna().to_numpy() for g in groups]
    if len(groups) < 2 or any(len(s) < 3 for s in samples):
        return {"status": "insufficient_data", "pairs": []}
    # choose parametric vs non-parametric on normality + equal variance
    norm_p = []
    for s in samples:
        try:
            norm_p.append(float(_st.shapiro(s).pvalue) if 3 <= len(s) <= 5000 else None)
        except Exception:  # noqa: BLE001
            norm_p.append(None)
    all_normal = all(p is None or p > 0.05 for p in norm_p) and any(p is not None for p in norm_p)
    try:
        levene_p = float(_st.levene(*samples, center="median").pvalue)
    except Exception:  # noqa: BLE001
        levene_p = None
    method = "anova" if (all_normal and (levene_p is None or levene_p > 0.05)) else "kruskal"
    try:
        if method == "anova":
            stat, main_p = _st.f_oneway(*samples)
        else:
            stat, main_p = _st.kruskal(*samples)
    except Exception:  # noqa: BLE001
        stat, main_p = None, None
    pairs = []
    raw = []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            a, b = samples[i], samples[j]
            if len(a) < 2 or len(b) < 2:
                continue
            try:
                if method == "anova":
                    _, p = _st.ttest_ind(a, b, equal_var=False)
                    tname = "welch_t"
                else:
                    _, p = _st.mannwhitneyu(a, b, alternative="two-sided")
                    tname = "mannwhitney_u"
            except Exception:  # noqa: BLE001
                continue
            raw.append((i, j, tname, float(p)))
    holm = _holm([r[3] for r in raw])
    for (i, j, tname, p), padj in zip(raw, holm):
        pairs.append({"a": _default(groups[i]), "b": _default(groups[j]),
                      "test": tname, "p": round(p, 6),
                      "p_holm": round(padj, 6), "significant": bool(padj < 0.05)})
    return {"status": "ok", "method": method, "statistic":
            round(float(stat), 6) if stat is not None else None,
            "p_value": round(float(main_p), 6) if main_p is not None else None,
            "normality_shapiro_p": {_default(g): (round(p, 6) if p is not None else None)
                                    for g, p in zip(groups, norm_p)},
            "levene_p": round(levene_p, 6) if levene_p is not None else None,
            "pairs": pairs}


# --------------------------------------------------------------------------
# 4. Publication style
# --------------------------------------------------------------------------

def apply_style(width_mm=89.0):
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 8,
        "axes.titlesize": 9,
        "axes.labelsize": 8,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "axes.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "lines.linewidth": 1.2,
        "lines.markersize": 4,
        "errorbar.capsize": 2.5,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "axes.grid": False,
        "savefig.dpi": 300,
        "pdf.fonttype": 42,   # embed TrueType fonts in PDF
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "figure.dpi": 100,
    })
    return width_mm


def figsize(width_mm, ratio=1.4):
    """Width in mm -> (w, h) in inches; ratio = height/width."""
    w_in = width_mm / 25.4
    return (w_in, w_in * ratio)


def _save(fig, outdir, name, fmts):
    paths = []
    for f in fmts:
        ext = f.lstrip(".")
        p = os.path.join(outdir, f"{name}.{ext}")
        if f in ("png", ".png"):
            fig.savefig(p, dpi=300)
        else:
            fig.savefig(p)
        paths.append(p)
    plt.close(fig)
    return paths


# --------------------------------------------------------------------------
# 5. Plotting functions
# --------------------------------------------------------------------------

def plot_box(df, group_col, y_col, outdir, width_mm, title=None, fmts=("pdf", "png")):
    apply_style(width_mm)
    groups = [g for g in df[group_col].dropna().unique()]
    groups = sorted(groups, key=str)
    data = [pd.to_numeric(df.loc[df[group_col] == g, y_col],
                          errors="coerce").dropna().to_numpy() for g in groups]
    fig, ax = plt.subplots(figsize=figsize(width_mm, 0.85))
    bp = ax.boxplot(data, showfliers=True, widths=0.6, patch_artist=True,
                    medianprops=dict(color="black", linewidth=1.1))
    for patch, color in zip(bp["boxes"], OKABE_ITO):
        patch.set_facecolor(color)
        patch.set_alpha(0.75)
    for el in bp["whiskers"] + bp["caps"]:
        el.set_color("#333333")
        el.set_linewidth(0.9)
    ax.set_xticklabels([str(g) for g in groups])
    ax.set_xlabel(group_col)
    ax.set_ylabel(y_col)
    if title:
        ax.set_title(title)
    fig.tight_layout()
    return _save(fig, outdir, "figure_box", fmts)


def plot_bar(df, group_col, y_col, outdir, width_mm, error_bar="sd",
             sig_pairs=None, title=None, ylabel=None, fmts=("pdf", "png")):
    apply_style(width_mm)
    s = group_summary(df, group_col, y_col, error_bar)
    groups = [x["group"] for x in s]
    means = [x["mean"] for x in s]
    errs = [x["error"] for x in s]
    fig, ax = plt.subplots(figsize=figsize(width_mm, 0.85))
    colors = [OKABE_ITO[i % len(OKABE_ITO)] for i in range(len(groups))]
    bars = ax.bar(range(len(groups)), means, yerr=errs, capsize=3,
                  color=colors, edgecolor="black", linewidth=0.5, width=0.65)
    ax.set_xticks(range(len(groups)))
    ax.set_xticklabels([str(g) for g in groups])
    ax.set_xlabel(group_col)
    ax.set_ylabel(ylabel or y_col)
    ax.set_ylim(bottom=0)
    if title:
        ax.set_title(title)
    if sig_pairs:
        annotate_significance(ax, sig_pairs, groups)
    fig.tight_layout()
    return _save(fig, outdir, "figure_bar", fmts)


def annotate_significance(ax, pairs, groups):
    """Draw brackets + stars above bar pairs. pairs: list of {a,b,significant}."""
    idx = {str(g): i for i, g in enumerate(groups)}
    ylim = ax.get_ylim()
    span = ylim[1] - ylim[0]
    level = 0
    for p in pairs:
        if not p.get("significant"):
            continue
        i, j = idx.get(str(p["a"])), idx.get(str(p["b"]))
        if i is None or j is None or i == j:
            continue
        y = ylim[1] + span * (0.06 + 0.05 * level)
        ax.plot([i, i, j, j], [y, y + span * 0.01, y + span * 0.01, y],
                color="black", linewidth=0.7)
        star = "***" if p["p_holm"] < 0.001 else "**" if p["p_holm"] < 0.01 else "*"
        ax.text((i + j) / 2, y + span * 0.02, star, ha="center", va="bottom",
                fontsize=8)
        level += 1
    ax.set_ylim(0, ylim[1] + span * (0.10 + 0.06 * level))


def plot_scatter(df, x_col, y_col, outdir, width_mm, hue_col=None, title=None,
                 fmts=("pdf", "png")):
    apply_style(width_mm)
    fig, ax = plt.subplots(figsize=figsize(width_mm, 0.9))
    if hue_col and hue_col in df.columns:
        for i, g in enumerate(sorted(df[hue_col].dropna().unique(), key=str)):
            m = df[hue_col] == g
            ax.scatter(df.loc[m, x_col], df.loc[m, y_col], s=10, alpha=0.7,
                       color=OKABE_ITO[i % len(OKABE_ITO)], label=str(g),
                       marker=MARKERS[i % len(MARKERS)], linewidths=0)
        ax.legend(title=hue_col, frameon=False)
    else:
        ax.scatter(df[x_col], df[y_col], s=12, alpha=0.6,
                   color=OKABE_ITO[0], linewidths=0)
    ax.set_xlabel(x_col)
    ax.set_ylabel(y_col)
    if title:
        ax.set_title(title)
    fig.tight_layout()
    return _save(fig, outdir, "figure_scatter", fmts)


def plot_line(df, x_col, y_col, outdir, width_mm, hue_col=None, title=None,
              fmts=("pdf", "png")):
    apply_style(width_mm)
    fig, ax = plt.subplots(figsize=figsize(width_mm, 0.85))
    if hue_col and hue_col in df.columns:
        for i, g in enumerate(sorted(df[hue_col].dropna().unique(), key=str)):
            sub = df[df[hue_col] == g].sort_values(x_col)
            ax.plot(sub[x_col], sub[y_col],
                    color=OKABE_ITO[i % len(OKABE_ITO)],
                    linestyle=LINESTYLES[i % len(LINESTYLES)],
                    marker=MARKERS[i % len(MARKERS)],
                    markersize=3, label=str(g))
        ax.legend(title=hue_col, frameon=False)
    else:
        sub = df.sort_values(x_col)
        ax.plot(sub[x_col], sub[y_col], color=OKABE_ITO[0], marker="o", markersize=3)
    ax.set_xlabel(x_col)
    ax.set_ylabel(y_col)
    if title:
        ax.set_title(title)
    fig.tight_layout()
    return _save(fig, outdir, "figure_line", fmts)


def plot_histogram(df, y_col, outdir, width_mm, title=None, fmts=("pdf", "png")):
    apply_style(width_mm)
    vals = pd.to_numeric(df[y_col], errors="coerce").dropna()
    fig, ax = plt.subplots(figsize=figsize(width_mm, 0.75))
    ax.hist(vals, bins="auto", color=OKABE_ITO[0], edgecolor="white",
            linewidth=0.4, alpha=0.85)
    ax.set_xlabel(y_col)
    ax.set_ylabel("Count")
    if title:
        ax.set_title(title)
    fig.tight_layout()
    return _save(fig, outdir, "figure_histogram", fmts)


def plot_heatmap(df, numeric_cols, outdir, width_mm, title=None, fmts=("pdf", "png")):
    apply_style(width_mm)
    cols = numeric_cols[:12]
    sub = df[cols].apply(pd.to_numeric, errors="coerce")
    corr = sub.corr(method="pearson").to_numpy()
    fig, ax = plt.subplots(figsize=figsize(width_mm, 1.0))
    im = ax.imshow(corr, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(cols)))
    ax.set_yticks(range(len(cols)))
    ax.set_xticklabels([str(c)[:14] for c in cols], rotation=45, ha="right",
                       fontsize=6)
    ax.set_yticklabels([str(c)[:14] for c in cols], fontsize=6)
    for i in range(len(cols)):
        for j in range(len(cols)):
            if not np.isnan(corr[i, j]):
                ax.text(j, i, f"{corr[i, j]:.2f}", ha="center", va="center",
                        fontsize=5.5)
    cbar = fig.colorbar(im, ax=ax, shrink=0.8)
    cbar.ax.tick_params(labelsize=6)
    cbar.set_label("Pearson r", fontsize=7)
    if title:
        ax.set_title(title)
    fig.tight_layout()
    return _save(fig, outdir, "figure_heatmap", fmts)


# --------------------------------------------------------------------------
# 6. Chart selection and caption
# --------------------------------------------------------------------------

def choose_chart(df, group_col, x_col, y_col, numeric_cols, explicit):
    if explicit:
        return explicit
    if group_col and y_col:
        return "bar"
    if x_col and y_col and pd.api.types.is_numeric_dtype(df[x_col]):
        return "scatter"
    if x_col and y_col:
        return "line"
    if y_col:
        return "histogram"
    if len(numeric_cols) >= 3:
        return "heatmap"
    return "histogram"


def _fmt_p(p):
    if p is None:
        return "p=NA"
    if p < 0.001:
        return "p<0.001"
    if p < 0.01:
        return "p<0.01"
    if p < 0.05:
        return "p<0.05"
    return f"p={p:.3f}"


def make_caption(chart, meta, group_col, x_col, y_col, error_bar, sig, s,
                 n_rows, title):
    lines = []
    kind = {"bar": "bar chart", "box": "box plot", "scatter": "scatter plot",
            "line": "line plot", "histogram": "histogram",
            "heatmap": "correlation heatmap"}.get(chart, chart)
    lines.append(f"{kind} of {y_col or x_col or 'the dataset'}"
                 + (f" by {group_col}" if group_col else "") + ".")
    if s and error_bar != "none":
        lines.append(f"Bars show mean ± {error_bar.upper()}"
                     + (" (95% confidence interval)" if error_bar == "ci"
                        else " (standard deviation)" if error_bar == "sd"
                        else " (standard error)") + ".")
    if s:
        nn = ", ".join(f"{x['group']}: n={x['n']}" for x in s)
        lines.append(f"Sample sizes: {nn}.")
    if sig and sig.get("pairs"):
        lines.append(f"Significance: {sig['method']}"
                     + (f" ({_fmt_p(sig['p_value'])})" if sig.get("p_value") is not None else "")
                     + "; pairwise tests corrected with Holm-Bonferroni"
                       "; * p<0.05, ** p<0.01, *** p<0.001.")
    lines.append(f"Source data: {os.path.basename(meta['path'])}"
                 + (f", table {meta['table']}" if meta.get("table") else "")
                 + f"; {n_rows} rows after cleaning.")
    if title:
        lines.append(f"Title: {title}.")
    return " ".join(lines)


# --------------------------------------------------------------------------
# 7. Main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data")
    ap.add_argument("--db")
    ap.add_argument("--table")
    ap.add_argument("--root")
    ap.add_argument("--chart", choices=["bar", "box", "scatter", "line",
                                        "histogram", "heatmap"])
    ap.add_argument("--x")
    ap.add_argument("--y")
    ap.add_argument("--group")
    ap.add_argument("--hue")
    ap.add_argument("--title")
    ap.add_argument("--ylabel")
    ap.add_argument("--error-bar", default="sd",
                    choices=["sd", "se", "ci", "none"])
    ap.add_argument("--width", type=float, default=89.0,
                    help="figure width in mm (89=single column, 183=double)")
    ap.add_argument("--fmt", default="pdf,png")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    try:
        if args.data:
            df, meta = load_data(args.data, args.table)
        elif args.db:
            df, meta = load_data(args.db, args.table)
        elif args.root:
            data, dbs = detect_inputs(args.root)
            src = dbs[0] if dbs else (data[0] if data else None)
            if not src:
                _fail(args.out, "no data files found")
                return 3
            df, meta = load_data(src, args.table)
        else:
            _fail(args.out, "provide --data, --db, or --root")
            return 3
    except Exception as e:  # noqa: BLE001
        _fail(args.out, f"load failed: {e}")
        return 3

    if df is None or len(df) == 0:
        _fail(args.out, "empty dataframe")
        return 3

    n_before = len(df)
    group_col = args.group
    if not group_col:
        cats = [c for c in df.columns if infer_role(df[c], len(df)) == "categorical"]
        if cats:
            group_col = cats[0]
    if group_col and group_col not in df.columns:
        group_col = None

    x_col = args.x if args.x in df.columns else None
    y_col = args.y if args.y in df.columns else None

    numeric_cols = [c for c in df.columns
                    if pd.api.types.is_numeric_dtype(df[c]) and c != group_col]
    if not y_col:
        if group_col and numeric_cols:
            y_col = numeric_cols[0]
        elif numeric_cols:
            y_col = numeric_cols[0]

    df, changes = clean(df, drop_missing=False, drop_outliers=False)
    n_after = len(df)
    field_dict = field_dictionary(df)

    chart = choose_chart(df, group_col, x_col, y_col, numeric_cols, args.chart)

    s = None
    sig = None
    if chart in ("bar", "box") and group_col and y_col:
        s = group_summary(df, group_col, y_col, args.error_bar)
        sig = group_significance(df, group_col, y_col)
    if chart == "bar" and group_col and y_col:
        sig_pairs = sig.get("pairs", []) if sig else []
        figures = plot_bar(df, group_col, y_col, args.out, args.width,
                           args.error_bar, sig_pairs, args.title, args.ylabel,
                           tuple(args.fmt.split(",")))
    elif chart == "box" and group_col and y_col:
        figures = plot_box(df, group_col, y_col, args.out, args.width,
                           args.title, tuple(args.fmt.split(",")))
    elif chart == "scatter" and x_col and y_col:
        figures = plot_scatter(df, x_col, y_col, args.out, args.width,
                               args.hue, args.title, tuple(args.fmt.split(",")))
    elif chart == "line" and x_col and y_col:
        figures = plot_line(df, x_col, y_col, args.out, args.width,
                            args.hue, args.title, tuple(args.fmt.split(",")))
    elif chart == "histogram" and y_col:
        figures = plot_histogram(df, y_col, args.out, args.width, args.title,
                                 tuple(args.fmt.split(",")))
    elif chart == "heatmap":
        figures = plot_heatmap(df, numeric_cols, args.out, args.width,
                               args.title, tuple(args.fmt.split(",")))
    else:
        # fall back to a histogram of the first numeric column
        if y_col:
            figures = plot_histogram(df, y_col, args.out, args.width,
                                     args.title, tuple(args.fmt.split(",")))
            chart = "histogram"
        else:
            _fail(args.out, "cannot select a chart for this data")
            return 3

    caption = make_caption(chart, meta, group_col, x_col, y_col,
                           args.error_bar, sig, s, n_after, args.title)

    payload = {
        "case_id": None,
        "status": "partial",
        "status_reason": "绘图流水线完成；请按 task.md 核对图型/标注/导出要求并回填 output_contract",
        "chart": chart,
        "chart_reason": chart_selection_reason(chart, group_col, x_col, y_col),
        "figures": figures,
        "caption": caption,
        "field_dictionary": field_dict,
        "cleaning": changes,
        "group_summary": s,
        "significance": sig,
        "n_before": n_before,
        "n_after": n_after,
        "input": meta,
        "export": {"format": args.fmt, "width_mm": args.width,
                   "dpi": 300, "pdf_fonttype": 42},
    }
    json_dump(payload, os.path.join(args.out, "plot_result.json"))
    with open(os.path.join(args.out, "caption.txt"), "w", encoding="utf-8") as f:
        f.write(caption + "\n")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def chart_selection_reason(chart, group_col, x_col, y_col):
    reasons = {
        "bar": f"categorical × continuous comparison ({group_col} × {y_col}); bars use position+length encoding with error bars",
        "box": f"distribution comparison across {group_col}; box shows median/quartiles/outliers honestly",
        "scatter": f"two continuous variables ({x_col}, {y_col}); position encoding shows relationship",
        "line": f"ordered x ({x_col}) vs continuous y ({y_col}); position+slope encoding shows trend",
        "histogram": f"distribution of {y_col}; position+length encoding of counts",
        "heatmap": "correlation among numeric variables; color encoding for r values",
    }
    return reasons.get(chart, "explicitly requested")


def _fail(out, message):
    os.makedirs(out, exist_ok=True)
    json_dump({"status": "failed", "status_reason": message},
              os.path.join(out, "plot_result.json"))
    log(message)


if __name__ == "__main__":
    sys.exit(main())
