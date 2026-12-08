"""The council deck's slide geometry and the template layouts it builds on,
shared by the template's build script (scripts/build_council_template.py)
and the deck (api.office_files.slides_bytes), so the two place the same
title, body and footer.

Lengths are EMU on the reference 16:9 slide; the deck scales them to the
template's own slide size.
"""

from __future__ import annotations

#: The slide size the positions are drawn for: 16:9, the shape a council
#: room's projector shows.
REFERENCE_SIZE = (12192000, 6858000)
MARGIN = 457200
TITLE_TOP, TITLE_HEIGHT = 300000, 600000
BODY_TOP = 1000000
#: The footer's top, measured up from the slide's bottom, and its height.
FOOTER_FROM_BOTTOM, FOOTER_HEIGHT = 650000, 560000

#: The layouts the deck uses, by name: a title alone, and a title over a
#: body placeholder (:data:`BODY_PLACEHOLDER`) holding the definitions.
TITLE_LAYOUT = "Title Only"
BODY_LAYOUT = "Title and Content"
BODY_PLACEHOLDER = 1
