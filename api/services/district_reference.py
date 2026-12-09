import re

UNMAPPED = "Unmapped"

# Canonical names follow the current official spellings used for the
# Karnataka districts represented in the bundled Census 2011 boundary file.
REFERENCE_DISTRICTS = [
    "Bagalkot",
    "Ballari",
    "Belagavi",
    "Bengaluru",
    "Bengaluru Rural",
    "Bidar",
    "Chamarajanagara",
    "Chikkaballapura",
    "Chikkamagaluru",
    "Chitradurga",
    "Dakshina Kannada",
    "Davanagere",
    "Dharwad",
    "Gadag",
    "Hassan",
    "Haveri",
    "Kalaburagi",
    "Kodagu",
    "Kolar",
    "Koppal",
    "Mandya",
    "Mysuru",
    "Raichur",
    "Ramanagara",
    "Shivamogga",
    "Tumakuru",
    "Udupi",
    "Uttara Kannada",
    "Vijayapura",
    "Yadgir",
]

_ALIASES = {
    "bagalkot": "Bagalkot",
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "bangalore rural": "Bengaluru Rural",
    "bengaluru rural": "Bengaluru Rural",
    "belgaum": "Belagavi",
    "belagavi": "Belagavi",
    "bellary": "Ballari",
    "ballari": "Ballari",
    "bidar": "Bidar",
    "bijapur": "Vijayapura",
    "vijayapura": "Vijayapura",
    "chamrajnagar": "Chamarajanagara",
    "chamarajanagara": "Chamarajanagara",
    "chikkaballapur": "Chikkaballapura",
    "chikkaballapura": "Chikkaballapura",
    "chikmagalur": "Chikkamagaluru",
    "chikkamagaluru": "Chikkamagaluru",
    "chitradurga": "Chitradurga",
    "dakshina kannada": "Dakshina Kannada",
    "davanagere": "Davanagere",
    "dharwad": "Dharwad",
    "gadag": "Gadag",
    "gulbarga": "Kalaburagi",
    "kalaburagi": "Kalaburagi",
    "hassan": "Hassan",
    "haveri": "Haveri",
    "kodagu": "Kodagu",
    "kolar": "Kolar",
    "koppal": "Koppal",
    "mandya": "Mandya",
    "mysore": "Mysuru",
    "mysuru": "Mysuru",
    "raichur": "Raichur",
    "ramanagara": "Ramanagara",
    "shimoga": "Shivamogga",
    "shivamogga": "Shivamogga",
    "tumkur": "Tumakuru",
    "tumakuru": "Tumakuru",
    "udupi": "Udupi",
    "uttara kannada": "Uttara Kannada",
    "yadgir": "Yadgir",
}


def normalize_district_key(value) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").strip().lower()).strip()


def canonical_district(value) -> str:
    """Map dataset and boundary-file aliases to the project's canonical name."""
    return _ALIASES.get(normalize_district_key(value), UNMAPPED)
