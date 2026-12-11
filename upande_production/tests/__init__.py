"""Shared test fixtures.

Warehouse mandatory fields vary by site (upande_core adds `custom_farm`, and
Global Defaults may carry no default company), so warehouse creation lives
here rather than being copy-pasted into every test module.

`frappe` is imported inside each helper, not at module scope, so the pure-maths
tests in test_projection_calc can run without a bench.
"""

def default_company() -> str:
    import frappe

    return (
        frappe.db.get_single_value("Global Defaults", "default_company")
        or frappe.db.get_value("Company", {}, "name")
    )


def default_uom() -> str:
    """Not every site ships the ERPNext default 'Nos'."""
    import frappe

    for candidate in ("Nos", "Piece", "Unit"):
        if frappe.db.exists("UOM", candidate):
            return candidate
    return frappe.db.get_value("UOM", {}, "name")


def ensure_supervisor_field() -> None:
    """Milestone ToDos need Warehouse.custom_supervisor (shipped by upande_core).

    Create it when absent so the milestone tests exercise the real path on a
    bare site instead of silently asserting nothing.
    """
    import frappe

    if frappe.get_meta("Warehouse").has_field("custom_supervisor"):
        return
    frappe.get_doc({
        "doctype": "Custom Field",
        "dt": "Warehouse",
        "fieldname": "custom_supervisor",
        "label": "Supervisor",
        "fieldtype": "Link",
        "options": "User",
        "insert_after": "warehouse_name",
    }).insert(ignore_permissions=True)
    frappe.clear_cache(doctype="Warehouse")


def farm_with_beds() -> str | None:
    """A Farm whose Farm Type includes 'Has Beds'.

    upande_core refuses to create a Bed under a farm that isn't configured for
    them, so bed tests need the right farm rather than whichever comes first.
    """
    import frappe

    # Prefer a farm that also takes zones: bed geometry tests draw zones on the bed. On a site with real
    # farms (Margin Par's live data) the first one with beds often has no zones, so look for both.
    both = frappe.db.sql(
        """select a.parent from `tabFarm Type Item` a join `tabFarm Type Item` b on a.parent = b.parent
        where a.parenttype = 'Farm' and a.farm_type = 'Has Beds' and b.farm_type = 'Has Zones' limit 1"""
    )
    if both:
        return both[0][0]
    row = frappe.db.get_value(
        "Farm Type Item", {"parenttype": "Farm", "farm_type": "Has Beds"}, "parent"
    )
    if row and frappe.db.count("Farm") > 1 and not frappe.db.exists("Farm", "Test Rose Farm"):
        # real farms but none with both types: the zone tests need one that is
        if frappe.db.has_table("Farm Type") and frappe.db.exists("Farm Type", "Has Zones"):
            return frappe.get_doc({
                "doctype": "Farm", "farm_name": "Test Rose Farm", "abbreviation": "TRF",
                "company": default_company(),
                "farm_type": [{"farm_type": "Has Beds"}, {"farm_type": "Has Zones"}],
            }).insert(ignore_permissions=True).name
    if row:
        return row
    existing = frappe.db.get_value("Farm", {}, "name")
    if existing or not frappe.db.exists("DocType", "Farm"):
        return existing
    # An empty site (Warehouse.custom_farm is mandatory there): make the one farm the tests need.
    return frappe.get_doc({
        "doctype": "Farm", "farm_name": "Test Rose Farm", "abbreviation": "TRF",
        "company": default_company(),
        "farm_type": [{"farm_type": "Has Beds"}, {"farm_type": "Has Zones"}],
    }).insert(ignore_permissions=True).name


def default_employee(user: str = "Administrator") -> str:
    """An Employee linked to `user`, creating one if none exists yet.

    Production Plan Task assigns work to an Employee, not a User directly --
    tests that exercise that path need one to hand.
    """
    import frappe

    existing = frappe.db.get_value("Employee", {"user_id": user}, "name")
    if existing:
        return existing
    return frappe.get_doc({
        "doctype": "Employee",
        "first_name": user.split("@")[0] if "@" in user else user,
        "gender": frappe.db.get_value("Gender", {}, "name"),
        "date_of_birth": "1990-01-01",
        "date_of_joining": frappe.utils.nowdate(),
        "company": default_company(),
        "status": "Active",
        "user_id": user,
    }).insert(ignore_permissions=True).name


def make_warehouse(name: str, supervisor: str | None = None) -> str:
    """Return a non-group Warehouse typed as a Greenhouse, creating it if needed."""
    import frappe

    if supervisor:
        ensure_supervisor_field()
    existing = frappe.db.get_value("Warehouse", {"warehouse_name": name}, "name")
    if existing:
        return existing

    doc = frappe.get_doc({
        "doctype": "Warehouse",
        "warehouse_name": name,
        "company": default_company(),
        "is_group": 0,
    })
    # Only set fields this site actually has — upande_core adds custom_farm
    # and custom_supervisor; a bare ERPNext site has neither.
    if doc.meta.has_field("custom_farm"):
        doc.custom_farm = farm_with_beds()
    # upande_core checks the warehouse role when validating bed structure.
    if doc.meta.has_field("warehouse_type") and frappe.db.exists(
        "Warehouse Type", "Greenhouse"
    ):
        doc.warehouse_type = "Greenhouse"
    if supervisor and doc.meta.has_field("custom_supervisor"):
        doc.custom_supervisor = supervisor
    return doc.insert(ignore_permissions=True).name


# ------------------------------------------------------------------ sites with the old apps
# A copy of a live site may still run upande_agriculture / upande_summer_flowers beside production (coexistence,
# production/logic/coexistence.py). Tests that need production to own the shared doctypes, or that fake the old
# apps on a site without them, must not run there: they would fail, and those that commit or ALTER a table would
# leave their records in a copy of live. Each decorator skips the whole class before its setUpClass (and before
# IntegrationTestCase makes or commits anything).


def old_apps_installed() -> tuple:
    """The old apps really installed on this site (never mocked)."""
    import frappe

    from upande_production.production.logic.coexistence import LEGACY_APPS

    return tuple(app for app in frappe.get_installed_apps() if app in LEGACY_APPS)


def site_coexisting() -> bool:
    """Production really yields to an old app on this site (not a faked coexistence)."""
    from upande_production.production.logic import coexistence

    coexistence.clear()
    try:
        return coexistence.coexisting()
    finally:
        coexistence.clear()


def _skip_class_when(when, reason):
    import unittest

    def decorate(cls):
        original = cls.__dict__.get("setUpClass")

        def setUpClass(klass):
            if when():
                raise unittest.SkipTest(reason)
            if original is not None:
                original.__func__(klass)
            else:
                super(cls, klass).setUpClass()

        cls.setUpClass = classmethod(setUpClass)
        return cls

    return decorate


# for tests that fake the old apps (coexistence.legacy_apps mocked) on a site that has neither
without_old_apps = _skip_class_when(old_apps_installed,
    "upande_agriculture / upande_summer_flowers are installed here: these tests fake them on a site without")
# for tests of production owning the shared doctypes (install hooks, ownership, workflows, saves)
not_coexisting = _skip_class_when(site_coexisting,
    "production coexists with the old apps on this site: they own these doctypes until the take-over")
# for read-only checks of a real coexisting site
only_coexisting = _skip_class_when(lambda: not site_coexisting(),
    "production does not coexist with the old apps on this site")
