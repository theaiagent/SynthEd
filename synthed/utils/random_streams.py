"""Stable child paths shared by simulation and export.

The factory uses the root and reserves children 0 and 1 for names and
backstories. Sobol designs use child 2. Appending a path below an existing
child leaves the other streams unchanged.
"""

import warnings
from hashlib import blake2b
from struct import unpack
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from ..agents.persona import StudentPersona


ENGINE = 3
OULAD = 4
REGISTRATION = 5


def generator(seed: int, *path: int) -> np.random.Generator:
    """Address a child directly so creation order cannot affect its draws."""
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=path))


def student_keys(students: list["StudentPersona"]) -> dict[str, tuple[int, ...]]:
    """Bind immutable labels to spawn keys once, before any withdrawals.

    UUIDs identify the owner of an existing stream but never seed a stream.
    The whole cohort uses entry positions if the display labels are ambiguous.
    """
    labels = [s.display_id for s in students]
    if not all(label and label.strip() for label in labels) or len(set(labels)) != len(labels):
        if len(students) > 1:
            warnings.warn(
                "Missing or repeated display_id values. Results repeat for the same seed and student "
                "order, but reordering students changes their random streams. Provide unique "
                "display_id values.",
                UserWarning, stacklevel=3,
            )
        return {s.id: (i,) for i, s in enumerate(students, start=1)}

    # A fixed-endian 128-bit digest provides four 32-bit words for SeedSequence.
    # Python's built-in string hash changes between processes.
    keys = {
        s.id: unpack("<4I", blake2b(s.display_id.encode("utf-8"), digest_size=16).digest())
        for s in students
    }
    if len(set(keys.values())) != len(keys):
        raise ValueError("Two display_id values map to the same simulation stream")
    return keys
