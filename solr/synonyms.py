"""Query-time synonyms for car rental vocabulary.

Rental sites describe the same thing with different words ("bags" on SIXT,
"suitcases" on Hertz, "luggage" in running text). Each group below is a set of
equivalent terms; a query for any of them also matches the others.
"""

SYNONYM_GROUPS = [
    ["luggage", "bags", "bag", "suitcase", "suitcases", "baggage", "trunk", "boot", "cargo"],
    ["suv", "suvs", "crossover", "4x4", "4wd", "awd"],
    ["minivan", "minibus", "mpv", "people carrier", "passenger van"],
    ["convertible", "cabrio", "cabriolet", "roadster", "spyder", "spider"],
    ["sedan", "saloon"],
    ["station wagon", "wagon", "estate"],
    ["pickup", "pick-up", "truck"],
    ["electric", "ev", "battery"],
    ["automatic", "auto"],
    ["manual", "stick shift", "stick"],
    ["seats", "seater", "passengers", "seat"],
    ["aircon", "a/c", "air conditioning"],
    ["cheap", "economy", "budget", "affordable"],
    ["small", "compact", "mini"],
    ["family", "families", "kids", "children"],
    ["luxury", "premium", "prestige", "executive"],
    ["sports car", "sportscar", "supercar"],
    ["vw", "volkswagen"],
    ["mercedes", "mercedes-benz", "benz"],
    ["chevy", "chevrolet"],
]
