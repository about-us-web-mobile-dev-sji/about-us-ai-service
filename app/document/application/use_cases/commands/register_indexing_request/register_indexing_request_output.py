from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class RegisterIndexingRequestOutput:
    status: Literal["accepted", "duplicate"]
