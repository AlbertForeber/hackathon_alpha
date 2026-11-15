import hashlib
import json
import re

import numpy as np
import pandas as pd

PIPELINE_VERSION = "independent-block-fragments-v1"


def fit_text(text, tokenizer, max_tokens=1024):
    ids = tokenizer.encode(text, add_special_tokens=True, truncation=False)
    if len(ids) <= max_tokens:
        return text, False
    budget = max_tokens - tokenizer.num_special_tokens_to_add(pair=False)
    ids = tokenizer.encode(text, add_special_tokens=False, truncation=False)
    prefix = tokenizer.decode(ids[:budget], skip_special_tokens=True)
    ends = list(re.finditer(r"[,:;.!?…—](?=\s|$)", prefix))
    shortened = prefix[: ends[-1].end()].rstrip()
    while len(tokenizer.encode(shortened, add_special_tokens=True)) > max_tokens:
        ends = list(re.finditer(r"[,:;.!?…—](?=\s|$)", shortened[:-1]))
        shortened = shortened[: ends[-1].end()].rstrip()
    return shortened, True


def params_text(value, type_raw, clean):
    if not value:
        return ""
    info = json.loads(value) if isinstance(value, str) else value
    if type_raw == 0 and (info.get("hasSidebar") or info.get("link")):
        return ""
    parts = []
    for key in ["title", "description", "fileName", "text", "alt"]:
        if isinstance(info.get(key), str):
            parts.append(clean(info[key]))
    for item in info.get("items", []) or []:
        if isinstance(item, str):
            parts.append(clean(item))
        elif isinstance(item, dict):
            parts.extend(
                clean(item[key])
                for key in ["title", "description", "text"]
                if isinstance(item.get(key), str)
            )
    for image in info.get("images", []) or []:
        if isinstance(image, dict) and isinstance(image.get("alt"), str):
            parts.append(clean(image["alt"]))
    return "\n".join(filter(None, parts))


def iter_source_blocks(row, clean):
    source_type = row["source_type"]
    blocks = row.get("source_blocks", [])
    for block in blocks:
        refs = block.get("source_refs", [])
        if source_type in ["webinars", "podcasts", "courses"]:
            parts = []
            if block.get("title"):
                parts.append("Подтема: " + clean(block["title"]) + ".")
            if block.get("is_main"):
                parts.append("Основная тема!")
            if block.get("text"):
                parts.append("Описание: " + clean(block["text"]))
            if source_type == "courses":
                parts.append("Недоступен всем." if block.get("is_closed") else "Открытый урок.")
                for child in block.get("content_blocks", []):
                    parts.append(clean(child.get("html")))
                    parts.append(params_text(child.get("params_raw"), child.get("type_raw"), clean))
                    refs = refs + child.get("source_refs", [])
            value = "\n".join(filter(None, parts))
        else:
            if source_type in ["articles", "documents"] and block.get("type_raw") == 8:
                continue
            value = "\n".join(
                filter(
                    None,
                    [
                        clean(block.get("html")),
                        params_text(block.get("params_raw"), block.get("type_raw"), clean),
                    ],
                )
            )
        if value.strip():
            yield value.strip(), refs


def build_fragment_entries(materials, tokenizer, clean, max_tokens=1024):
    rows = []
    for row in materials.to_dict("records"):
        current, refs, shortened, order = "", [], False, 0
        blocks = iter_source_blocks(row, clean)
        for value, block_refs in blocks:
            candidate = current + "\n" + value if current else value
            if len(tokenizer.encode(candidate, add_special_tokens=True)) <= max_tokens:
                current, refs = candidate, refs + block_refs
                continue
            if current:
                rows.append(fragment_entry(row["material_id"], order, current, refs, shortened))
                order += 1
            current, shortened = fit_text(value, tokenizer, max_tokens)
            refs = list(block_refs)
        if current:
            rows.append(fragment_entry(row["material_id"], order, current, refs, shortened))
    columns = [
        "entry_id",
        "material_id",
        "entry_kind",
        "fragment_order",
        "text",
        "source_refs",
        "text_hash",
        "text_shortened",
    ]
    return pd.DataFrame(rows, columns=columns)


def fragment_entry(material_id, order, text, refs, shortened):
    return dict(
        entry_id=f"{material_id}/fragment/{order}",
        material_id=material_id,
        entry_kind="fragment",
        fragment_order=order,
        text=text,
        source_refs=json.dumps(refs, ensure_ascii=False),
        text_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        text_shortened=shortened,
    )


def build_search_entries(materials, fragments, tokenizer, max_tokens=1024):
    rows = []
    for row in materials.to_dict("records"):
        value, shortened = fit_text(row["embedding_text"], tokenizer, max_tokens)
        rows.append(
            dict(
                entry_id=row["material_id"] + "/material",
                material_id=row["material_id"],
                entry_kind="material",
                fragment_order=-1,
                text=value,
                source_refs="[]",
                text_hash=hashlib.sha256(value.encode("utf-8")).hexdigest(),
                text_shortened=shortened,
            )
        )
    return pd.concat([pd.DataFrame(rows), fragments], ignore_index=True)


def aggregate_entry_scores(entries, scores, entry_top_k=100, support_boost=0.05):

    scored = entries.copy()
    scored["entry_score"] = np.asarray(scores, dtype=float)
    scored = scored.sort_values(["entry_score", "entry_id"], ascending=[False, True])
    hits = scored.head(max(0, int(entry_top_k)))
    card_hits = set(hits.loc[hits.entry_kind == "material", "material_id"])
    fragment_hits = set(hits.loc[hits.entry_kind == "fragment", "material_id"])
    best = scored.drop_duplicates("material_id").copy()
    best = best.rename(
        columns={
            "text": "document_text",
            "entry_score": "semantic_score",
            "entry_id": "document_entry_id",
            "entry_kind": "document_entry_kind",
        }
    )
    best["material_in_top"] = best.material_id.isin(card_hits)
    best["fragment_in_top"] = best.material_id.isin(fragment_hits)
    best["in_candidate_pool"] = best.material_id.isin(card_hits | fragment_hits)
    best["support_bonus"] = (best.material_in_top & best.fragment_in_top).astype(
        float
    ) * support_boost
    best["embedding_score"] = best.semantic_score + best.support_bonus
    best["best_fragment"] = best.document_text
    best["best_fragment_number"] = best.fragment_order
    return best.sort_values(
        ["embedding_score", "material_id"], ascending=[False, True]
    ).reset_index(drop=True)


def evaluate_material_pool(
    model,
    evaluation_frame,
    entries,
    prompt,
    batch_size,
    evaluate_group,
    model_label,
    entry_top_k=100,
    support_boost=0.05,
):
    vectors = model.encode(
        entries.text.tolist(),
        batch_size=batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=True,
    ).astype("float32")
    parts, metrics = [], []
    for query_id, group in evaluation_frame.groupby("query_id", sort=True):
        query = model.encode(
            [group.iloc[0].query_text],
            prompt=prompt,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )[0].astype("float32")
        scored = aggregate_entry_scores(entries, vectors @ query, entry_top_k, support_boost)
        cols = [
            "material_id",
            "semantic_score",
            "support_bonus",
            "embedding_score",
            "material_in_top",
            "fragment_in_top",
            "in_candidate_pool",
        ]
        group = group.drop(columns=[c for c in cols if c != "material_id" and c in group]).merge(
            scored[cols], on="material_id"
        )
        group["model_embedding_score"] = group.embedding_score
        group["model_embedding_rank"] = group.model_embedding_score.rank(
            method="first", ascending=False
        ).astype(int)
        group["evaluated_model"] = model_label
        parts.append(group)
        values = evaluate_group(group, "model_embedding_score")
        values["query_id"] = query_id
        metrics.append(values)
        print("Evaluated:", len(metrics), "/", evaluation_frame.query_id.nunique())
    return pd.concat(parts, ignore_index=True), pd.DataFrame(metrics)
