from ..contracts import ContentBlock


def create_content_text(blocks: list[ContentBlock]):
    """
    Создание 1) единого материала 2) разбиение на фрагменты"""
    # важна выгрузка в определенном порядке, чтобы context_text был в порядке
    # чтобы потом проверять фрагменты
