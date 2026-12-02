"""The Health page read model (#555, ADR-0061).

Every card is derived from data on each read; nothing here is stored except the
viewer's Pin/Hide arrangement and tip history on ``UserSettings.health_page``.
``contract.py`` is the wire shape, ``registry.py`` lists the card builders,
``assemble.py`` turns their cards into the page.
"""
