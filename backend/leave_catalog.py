"""Canonical catalog of leave reasons and allocations for Romania."""

LEAVE_REASON_CATALOG = {
    "Annual leave": {
        "type": "normal",
        "default_allocation": 21,
        "recommended_days": 20,
        "display_order": 1,
    },
    "Unpaid leave": {
        "type": "special",
        "default_allocation": 30,
        "recommended_days": 30,
        "display_order": 2,
    },
    "Employee's wedding": {
        "type": "special",
        "default_allocation": 5,
        "recommended_days": 5,
        "display_order": 3,
    },
    "Child's wedding": {
        "type": "special",
        "default_allocation": 2,
        "recommended_days": 2,
        "display_order": 4,
    },
    "Birth of a child": {
        "type": "special",
        "default_allocation": 5,
        "recommended_days": 5,
        "display_order": 5,
    },
    "Paternity leave": {
        "type": "special",
        "default_allocation": 10,
        "recommended_days": 10,
        "display_order": 6,
    },
    "Care for a sick child": {
        "type": "special",
        "default_allocation": 5,
        "recommended_days": 5,
        "display_order": 7,
    },
    "Family bereavement (spouse, child, parents, in-laws)": {
        "type": "special",
        "default_allocation": 3,
        "recommended_days": 3,
        "display_order": 8,
    },
    "Family bereavement (grandparents, siblings)": {
        "type": "special",
        "default_allocation": 1,
        "recommended_days": 1,
        "display_order": 9,
    },
    "Blood donation": {
        "type": "special",
        "default_allocation": 1,
        "recommended_days": 1,
        "display_order": 10,
    },
}

LEAVE_REASONS = list(LEAVE_REASON_CATALOG.keys())
