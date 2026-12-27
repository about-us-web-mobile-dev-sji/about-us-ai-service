from enum import Enum


class IndexingRequestRegistration(Enum):
    CREATED = "created"
    DUPLICATE = "duplicate"
    CONFLICT = "conflict"
