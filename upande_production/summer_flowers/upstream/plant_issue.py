"""plant_issue is production's own now (summer_flowers.plant_issue); kept so old imports of this path still work."""

from upande_production.summer_flowers.upstream import make_getattr

__getattr__ = make_getattr(["upande_production.summer_flowers.plant_issue"], "plant_issue")
