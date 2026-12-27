"""Sentinel setup-ability catalog for the Breakpoint.

Only placeable / setup utility is profiled. Instant or reactive abilities
(flashes, heals, ultimates that are not placed) are excluded so every claim
is about a setup a coach can plan to break.
"""

MAPS = ("haven", "lotus")

# agent -> {ability: is_primary_setup}
# Primary = the placed piece that defines the setup (wire, bot, turret...).
# Secondary = supporting placed utility (cage, camera, swarm...).
SENTINEL_SETUP = {
    "cypher": {"trapwire": True, "spycam": False, "cyber-cage": False},
    "killjoy": {"alarmbot": True, "turret": True, "nanoswarm": False},
    "chamber": {"trademark": True},
    "vyse": {"razorvine": True, "arc-rose": True, "shear": True},
    "deadlock": {"sonic-sensor": True, "barrier-mesh": True, "gravnet": False},
    "sage": {"barrier-orb": True, "slow-orb": False},
    # Veto (2025 sentinel). Ability names verified against the supplement
    # census during the first full run; unknown names are reported, not
    # silently dropped (see aggregate validation output).
    "veto": {"chokehold": True, "crosscut": False, "interceptor": True},
}

SENTINEL_AGENTS = frozenset(SENTINEL_SETUP)

# Map bounds in cm, verified identical across series in exploration.
# The pipeline still reads bounds from the feed and reconciles against these.
EXPECTED_BOUNDS = {
    "haven": {"min": {"x": -3700.0, "y": -14100.0}, "max": {"x": 7450.0, "y": -1800.0}},
    "lotus": {"min": {"x": 300.0, "y": -5500.0}, "max": {"x": 11000.0, "y": 6550.0}},
}

HOTSPOT_RADIUS_CM = 500.0    # hotspot claim radius (5 m circle)
HOTSPOT_MIN_ROUNDS = 3
SITE_EPS_CM = 1400.0         # bomb-plant site anchor clustering
SITE_MIN_POINTS = 15
POSITION_MARGIN_CM = 1000.0  # casts further outside bounds are outliers
