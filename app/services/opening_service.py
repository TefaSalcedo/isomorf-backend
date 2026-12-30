from uuid import UUID

from fastapi import HTTPException, status

from app.schemas.element import OPENING_TYPES, ElementType

HOST_TYPES = frozenset({ElementType.WALL, ElementType.SLAB})


def opening_host_id(element_type: ElementType, properties: dict) -> UUID | None:
    raw_id = properties.get('host_id')
    if element_type not in OPENING_TYPES or raw_id is None:
        return None
    try:
        return UUID(raw_id)
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail='Invalid opening host_id') from exc


def validate_opening_host(host_type: ElementType | None) -> None:
    if host_type not in HOST_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail='Opening host_id must reference a wall or slab in this project',
        )
