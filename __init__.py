# -*- coding: utf-8 -*-
"""SchémANC : dessiner une filière d'assainissement non collectif dans QGIS."""


def classFactory(iface):
    """Point d'entrée de QGIS. L'import reste ici : le socle sert aussi sans QGIS."""
    from .plugin import SchemANC

    return SchemANC(iface)
