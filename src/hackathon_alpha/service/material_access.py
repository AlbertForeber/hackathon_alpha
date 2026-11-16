from hackathon_alpha.repository.db.engine import sessionLocal
from hackathon_alpha.repository.material_crud import get_material_access_types


async def load_material_access_types(material_ids):
    async with sessionLocal() as session:
        return await get_material_access_types(session, material_ids)
