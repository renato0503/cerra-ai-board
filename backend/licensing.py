"""Helpers for presenting bundled Python distribution notices."""

import re
from pathlib import Path


NOTICE_NAME = re.compile(r"(?i)^(?:licen[cs]e|copying|notice)(?:\..*)?$")


def is_notice_file(relative_path):
    relative_path = Path(str(relative_path))
    return NOTICE_NAME.fullmatch(relative_path.name) is not None or any(
        part.casefold() == "licenses" for part in relative_path.parts
    )


def notices_for(distribution):
    notices = []
    for item in distribution.files or ():
        if not is_notice_file(item):
            continue
        path = Path(distribution.locate_file(item))
        if path.is_file():
            notices.append(
                (Path(str(item)).as_posix(), path.read_text("utf8", errors="replace"))
            )
    return sorted(notices)
