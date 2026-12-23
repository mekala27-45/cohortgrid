"""Display segment curves without merging names when a renderer collapses whitespace."""

import json
import re
from collections import defaultdict


def _quoted(name):
    # JSON escapes line breaks, tabs and literal backslashes. Make additional
    # spaces and Unicode whitespace visible while keeping the string reversible.
    return re.sub(
        r"(?<= ) |[^\S ]", lambda m: f"\\u{ord(m[0]):04x}",
        json.dumps(name, ensure_ascii=False),
    )


def labeled_segments(segments):
    """Keep the original order and spelling unless two labels look the same."""
    groups = defaultdict(list)
    for name in segments:
        groups[" ".join(name.split())].append(name)

    labels = {}
    pending = [text for text, names in groups.items() if len(names) > 1]
    while pending:
        for name in groups.pop(pending.pop(), ()):
            label = labels[name] = _quoted(name)
            # A different segment might literally be the quoted string.
            if label in groups:
                pending.append(label)
    for name, curve in segments.items():
        yield labels.get(name, name), curve
