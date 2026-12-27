from app.document.domain.entities.box import Box


def merge_into_lines(boxes: list[Box]) -> tuple[Box, ...]:
    """Regroupe les boîtes de mots consécutifs situés sur la même ligne."""
    lines: list[Box] = []
    for box in boxes:
        if lines and _same_line(lines[-1], box):
            lines[-1] = lines[-1].union(box)
        else:
            lines.append(box)
    return tuple(lines)


def _same_line(line: Box, box: Box) -> bool:
    overlap = min(line.bottom, box.bottom) - max(line.top, box.top)
    smallest_height = min(line.bottom - line.top, box.bottom - box.top)
    return overlap > 0.5 * smallest_height
