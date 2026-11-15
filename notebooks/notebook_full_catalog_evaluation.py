import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
from notebook_fragment_pipeline import evaluate_material_pool

METRICS = ["ndcg_at_10", "precision_at_10", "strong_recall_at_10", "mrr"]


def load_full_catalog_labels(data_dir):
    data_dir = Path(data_dir)
    labels = pd.read_parquet(data_dir / "qwen_all_queries_ranked.parquet")
    run_dir = data_dir / "checkpoints" / labels.run_id.iloc[0]
    materials = pd.read_parquet(run_dir / "materials_snapshot.parquet")
    queries = pd.read_parquet(run_dir / "queries_snapshot.parquet")
    return labels, materials, queries


def load_query_split(query_ids, split_path, reference_path=None, seed=42):
    ids = sorted(set(query_ids))
    split_path = Path(split_path)
    if split_path.exists():
        split = pd.read_csv(split_path)
    elif reference_path is not None and Path(reference_path).exists():
        split = pd.read_csv(reference_path)
    else:
        shuffled = np.random.default_rng(seed).permutation(ids)
        n = max(1, round(len(ids) * 0.1))
        test, validation = set(shuffled[:n]), set(shuffled[n : 2 * n])
        split = pd.DataFrame(
            [
                {
                    "query_id": qid,
                    "split": "test"
                    if qid in test
                    else "validation"
                    if qid in validation
                    else "train",
                }
                for qid in ids
            ]
        )
    if not split_path.exists():
        split.to_csv(split_path, index=False, encoding="utf-8-sig")
    return split


def load_frozen_entries(path, material_ids):
    return pd.read_parquet(path)


def evaluation_id(labels, entries, split):
    digest = hashlib.sha256()
    for frame, columns, sort in [
        (
            labels,
            [
                "query_id",
                "material_id",
                "query_text",
                "document_hash",
                "pseudo_relevance_grade",
                "run_id",
            ],
            ["query_id", "material_id"],
        ),
        (
            entries,
            ["entry_id", "material_id", "text", "entry_kind", "entry_top_k", "support_boost"],
            ["entry_id"],
        ),
        (split, ["query_id", "split"], ["query_id"]),
    ]:
        values = frame.sort_values(sort)[columns]
        digest.update(pd.util.hash_pandas_object(values, index=False).to_numpy().tobytes())
    return digest.hexdigest()[:20]


def evaluate_query_group(group, score_column, k=10):
    ordered = group.sort_values([score_column, "material_id"], ascending=[False, True])
    grades = ordered.pseudo_relevance_grade.to_numpy(dtype=float)

    def dcg(values):
        values = values[:k]
        return float(np.sum((2**values - 1) / np.log2(np.arange(2, len(values) + 2))))

    ideal = dcg(np.sort(grades)[::-1])
    strong = np.flatnonzero(grades == 3)
    return {
        "ndcg_at_10": dcg(grades) / ideal if ideal else 0.0,
        "precision_at_10": float((grades[:k] >= 2).sum() / k),
        "strong_recall_at_10": float((grades[:k] == 3).sum() / len(strong)) if len(strong) else 0.0,
        "mrr": float(1 / (strong[0] + 1)) if len(strong) else 0.0,
    }


def score_full_catalog(model, test_labels, entries, prompt, batch_size, model_label, eval_id):
    scored, per_query = evaluate_material_pool(
        model,
        test_labels,
        entries,
        prompt,
        batch_size,
        evaluate_query_group,
        model_label,
        int(entries.entry_top_k.iloc[0]),
        float(entries.support_boost.iloc[0]),
    )
    scored["evaluation_id"] = eval_id
    per_query["evaluation_id"] = eval_id
    summary = pd.DataFrame(
        [
            {
                "model": model_label,
                "evaluation_id": eval_id,
                "teacher_run_id": test_labels.run_id.iloc[0],
                "test_query_count": per_query.query_id.nunique(),
                **{metric: per_query[metric].mean() for metric in METRICS},
            }
        ]
    )
    return scored, per_query, summary
