from hackathon_alpha.repository.course_progress_crud import get_course_progress
from hackathon_alpha.repository.db.engine import sessionLocal


async def load_course_progress(user_id, material_ids):
    course_ids = [material_id for material_id in material_ids if material_id.startswith("courses:")]

    if not course_ids:
        return {}

    async with sessionLocal() as session:
        return await get_course_progress(session, user_id, course_ids)
