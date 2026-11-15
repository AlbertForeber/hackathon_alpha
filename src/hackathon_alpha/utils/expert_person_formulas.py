from math import isfinite


def labels_weight_sum(topics_count, tags_count, topic_w, tag_w):
    return topic_w * topics_count + tag_w * tags_count


def user_level_in_material(known_tags_expertise, known_topics_expertise, topic_w, tag_w):
    weight_sum = labels_weight_sum(
        len(known_topics_expertise), len(known_tags_expertise), topic_w, tag_w
    )
    if weight_sum == 0:
        return 0.0
    return (topic_w * sum(known_topics_expertise) + tag_w * sum(known_tags_expertise)) / weight_sum


def centering_difficult(material_difficult):
    if material_difficult is None:
        return 0.0

    if not isfinite(material_difficult):
        return 0.0

    if not 0 <= material_difficult <= 1:
        raise ValueError("material difficulty must be in [0, 1]")

    return 2 * material_difficult - 1  # [-1, 1]


def boost_penalty_for_expertise(
    material_difficult,
    known_tags_expertise,
    known_topics_expertise,
    lambda_w=0.2,
    topic_w=2,
    tag_w=1,
):
    return (
        lambda_w
        * centering_difficult(material_difficult)
        * user_level_in_material(known_tags_expertise, known_topics_expertise, topic_w, tag_w)
    )
