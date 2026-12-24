-- FL8: what happened, one row each, from which Flights learns its times: `what` is 'curb'
-- (the gate to the curb, from Got her), 'taxi' (touchdown to the gate, FL9) or 'security'
-- (into the line to the gate, from "we're at the gate"). `place` is what it's kept per:
-- 'SFO:4:bag' (airport, traveller, a bag or not), 'SFO' (airport), 'SFO:T2:precheck'
-- (airport, terminal, lane). A learned time is the median of a place's last five.
CREATE TABLE flight_observed (
    id INTEGER PRIMARY KEY,
    what TEXT NOT NULL CHECK (what IN ('curb', 'taxi', 'security')),
    place TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    flight_id INTEGER REFERENCES flights (id) ON DELETE SET NULL,
    at TEXT NOT NULL
);
CREATE INDEX flight_observed_place ON flight_observed (what, place, at);

-- FL8: a time someone said ("SFO security is more like 20 minutes"). It wins over what's
-- learned, for its airport.
CREATE TABLE flight_said (
    what TEXT NOT NULL CHECK (what IN ('curb', 'taxi', 'security')),
    place TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    member_id INTEGER REFERENCES members (id) ON DELETE SET NULL,
    at TEXT NOT NULL,
    PRIMARY KEY (what, place)
);
