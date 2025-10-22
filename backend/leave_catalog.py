"""Canonical catalog of leave reasons and allocations for Romania."""

LEAVE_REASON_CATALOG = {
    "Concediu de odihnă": {
        "type": "normal",
        "default_allocation": 21,
        "recommended_days": 20,
        "display_order": 1,
    },
    "Concediu fără plată": {
        "type": "special",
        "default_allocation": 30,
        "recommended_days": 30,
        "display_order": 2,
    },
    "Căsătoria salariatului": {
        "type": "special",
        "default_allocation": 5,
        "recommended_days": 5,
        "display_order": 3,
    },
    "Căsătoria unui copil": {
        "type": "special",
        "default_allocation": 2,
        "recommended_days": 2,
        "display_order": 4,
    },
    "Nașterea unui copil": {
        "type": "special",
        "default_allocation": 5,
        "recommended_days": 5,
        "display_order": 5,
    },
    "Concediu paternal": {
        "type": "special",
        "default_allocation": 10,
        "recommended_days": 10,
        "display_order": 6,
    },
    "Îngrijirea copilului bolnav": {
        "type": "special",
        "default_allocation": 5,
        "recommended_days": 5,
        "display_order": 7,
    },
    "Deces în familie (soț/soție, copil, părinți, socri)": {
        "type": "special",
        "default_allocation": 3,
        "recommended_days": 3,
        "display_order": 8,
    },
    "Deces în familie (bunici, frați, surori)": {
        "type": "special",
        "default_allocation": 1,
        "recommended_days": 1,
        "display_order": 9,
    },
    "Donare de sânge": {
        "type": "special",
        "default_allocation": 1,
        "recommended_days": 1,
        "display_order": 10,
    },
}

LEAVE_REASONS = list(LEAVE_REASON_CATALOG.keys())
