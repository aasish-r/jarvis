"""The Health page read model (#555, ADR-0061).

It composes fitness, nutrition, sleep, health, goals and settings, so it lives
outside ``app/domains`` (the same layer as ``app/widgets``) and stays out of the
domain import graph. Every card is derived from data on each read; nothing here
is stored except the viewer's Pin/Hide arrangement and tip history on
``UserSettings.health_page``. ``contract.py`` is the wire shape, ``registry.py``
lists the card builders, ``assemble.py`` turns their cards into the page and
``router.py`` serves ``/api/health/page``.
"""
