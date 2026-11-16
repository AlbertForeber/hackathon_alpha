from collections import defaultdict

W1 = 1
W2 = 1
K = 60


def calculate_rrf(
    l1: list[tuple[str, float]],
    l2: list[tuple[str, float]],
) -> list[tuple[str, float]]:
    """Обе входные выдачи уже отсортированы по возрастанию расстояния"""
    scores: defaultdict[str, float] = defaultdict(float)

    for hits, weight in ((l1, W1), (l2, W2)):
        unique_ids = dict.fromkeys(item for item, _ in hits)

        for rank, material_id in enumerate(unique_ids, start=1):
            scores[material_id] += weight / (K + rank)

    return sorted(
        scores.items(),
        key=lambda item: (-item[1], item[0]),
    )
