"""B-cubed precision, recall and F1 for campaign clustering.

Evaluation items are every planted campaign indicator plus every decoy.
Truth: each campaign is a cluster; each decoy is its own singleton.
Prediction: each predicted campaign is a cluster; anything unassigned is a singleton.
So pulling a decoy into a campaign costs precision, and splitting or missing
part of a campaign costs recall.
"""

from scamgraph.models import AnswerKey


def labels_from_clusters(clusters: dict[str, list[str]], items: set[str]) -> dict[str, str]:
    labels = {item: f"single:{item}" for item in items}
    for cid, members in clusters.items():
        for m in members:
            if m in items:
                labels[m] = cid
    return labels


def bcubed(truth: dict[str, str], predicted: dict[str, str]) -> dict[str, float]:
    by_truth, by_pred = {}, {}
    for item in truth:
        by_truth.setdefault(truth[item], set()).add(item)
        by_pred.setdefault(predicted[item], set()).add(item)
    precision = recall = 0.0
    for item in truth:
        same_pred = by_pred[predicted[item]]
        same_truth = by_truth[truth[item]]
        overlap = len(same_pred & same_truth)
        precision += overlap / len(same_pred)
        recall += overlap / len(same_truth)
    n = len(truth)
    p, r = precision / n, recall / n
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4)}


def score(key: AnswerKey, predicted: dict[str, list[str]]) -> dict:
    decoys = {d for items in key.decoys.values() for d in items}
    items = {m for members in key.campaigns.values() for m in members} | decoys
    result = bcubed(labels_from_clusters(key.campaigns, items),
                    labels_from_clusters(predicted, items))
    assigned = {m for members in predicted.values() for m in members}
    result["campaigns_planted"] = len(key.campaigns)
    result["campaigns_found"] = len(predicted)
    result["decoys_pulled_in"] = len(assigned & decoys)
    result["background_pulled_in"] = len(assigned - items)
    return result
