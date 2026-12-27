-- Runs at every start. What is there already stays as it is.

CREATE TABLE IF NOT EXISTS setting (
  name  TEXT PRIMARY KEY,
  value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS city (
  id       INTEGER PRIMARY KEY,
  name     TEXT NOT NULL UNIQUE,
  state    TEXT NOT NULL,             -- state and districts as they are written in the market data
  district TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS item (
  id       INTEGER PRIMARY KEY,
  name     TEXT NOT NULL UNIQUE,
  hindi    TEXT NOT NULL,
  category TEXT NOT NULL,
  unit     TEXT NOT NULL,             -- kg, litre, bundle or pack
  market   TEXT                       -- its names in the market data, separated by |, if it is sold there
);

CREATE TABLE IF NOT EXISTS account (
  id        INTEGER PRIMARY KEY,
  role      TEXT NOT NULL CHECK (role IN ('stall', 'supplier')),
  phone     TEXT NOT NULL UNIQUE,     -- ten digits, also the name to log in with
  password  TEXT NOT NULL,
  name      TEXT NOT NULL,
  city      INTEGER NOT NULL REFERENCES city,
  area      TEXT NOT NULL DEFAULT '',
  about     TEXT NOT NULL DEFAULT '',
  since     TEXT NOT NULL,
  min_order REAL NOT NULL DEFAULT 0,  -- the rest is for suppliers
  fee       REAL NOT NULL DEFAULT 0,
  hours     INTEGER NOT NULL DEFAULT 24
);

CREATE TABLE IF NOT EXISTS failed_login (
  phone TEXT NOT NULL,
  time  REAL NOT NULL
);

-- Wholesale prices in rupees for one unit. 'usual' is the price most of the goods were sold for.
CREATE TABLE IF NOT EXISTS price (
  item   INTEGER NOT NULL REFERENCES item,
  city   INTEGER NOT NULL REFERENCES city,
  day    TEXT NOT NULL,
  low    REAL NOT NULL,
  usual  REAL NOT NULL CHECK (usual > 0),
  high   REAL NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('market', 'people')),
  PRIMARY KEY (item, city, day)
) WITHOUT ROWID;

-- What people paid at the market themselves. Fills the days without official prices.
CREATE TABLE IF NOT EXISTS report (
  item    INTEGER NOT NULL REFERENCES item,
  city    INTEGER NOT NULL REFERENCES city,
  day     TEXT NOT NULL,
  account INTEGER NOT NULL REFERENCES account,
  price   REAL NOT NULL CHECK (price > 0),
  PRIMARY KEY (item, city, day, account)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS stock (
  stall  INTEGER NOT NULL REFERENCES account,
  item   INTEGER NOT NULL REFERENCES item,
  amount REAL NOT NULL CHECK (amount >= 0),
  low    REAL NOT NULL CHECK (low >= 0),    -- warn from here on
  full   REAL NOT NULL CHECK (full >= low), -- buy up to here
  PRIMARY KEY (stall, item)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS movement (
  id     INTEGER PRIMARY KEY,
  stall  INTEGER NOT NULL REFERENCES account,
  item   INTEGER NOT NULL REFERENCES item,
  day    TEXT NOT NULL,
  change REAL NOT NULL,
  reason TEXT NOT NULL CHECK (reason IN ('used', 'wasted', 'bought', 'delivered', 'counted')),
  price  REAL                         -- what one unit cost, if it was bought
);
CREATE INDEX IF NOT EXISTS movement_of_stall ON movement (stall, item, day);

CREATE TABLE IF NOT EXISTS offer (
  supplier INTEGER NOT NULL REFERENCES account,
  item     INTEGER NOT NULL REFERENCES item,
  price    REAL NOT NULL CHECK (price > 0),
  PRIMARY KEY (supplier, item)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS orders (
  id        INTEGER PRIMARY KEY,
  stall     INTEGER NOT NULL REFERENCES account,
  supplier  INTEGER NOT NULL REFERENCES account,
  state     TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'confirmed', 'delivered', 'cancelled', 'declined')),
  note      TEXT NOT NULL DEFAULT '',
  fee       REAL NOT NULL,
  day       TEXT NOT NULL,
  delivered TEXT,
  paid      TEXT
);
CREATE INDEX IF NOT EXISTS orders_of_stall ON orders (stall, state);
CREATE INDEX IF NOT EXISTS orders_of_supplier ON orders (supplier, state);

CREATE TABLE IF NOT EXISTS line (
  orders INTEGER NOT NULL REFERENCES orders,
  item   INTEGER NOT NULL REFERENCES item,
  amount REAL NOT NULL CHECK (amount > 0),
  price  REAL NOT NULL CHECK (price > 0),
  PRIMARY KEY (orders, item)
) WITHOUT ROWID;

-- One review from each side of a delivered order.
CREATE TABLE IF NOT EXISTS review (
  orders INTEGER NOT NULL REFERENCES orders,
  author TEXT NOT NULL CHECK (author IN ('stall', 'supplier')),
  stars  INTEGER NOT NULL CHECK (stars BETWEEN 1 AND 5),
  text   TEXT NOT NULL DEFAULT '',
  day    TEXT NOT NULL,
  PRIMARY KEY (orders, author)
) WITHOUT ROWID;
