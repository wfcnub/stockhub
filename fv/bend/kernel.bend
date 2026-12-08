import Base

type Bucket is Data:
  Historical{}
  Aggressive{}
  Confirmed{}
  Unclassified{}

type Config is Data:
  Config{
    left_window: Nat,
    agg_min: Nat,
    agg_max: Nat,
    conf_min: Nat,
    conf_max: Nat
  }

def cfg_left(cfg: Config) -> Nat:
  match cfg:
    case Config{lw, _, _, _, _}:
      lw

def cfg_agg_min(cfg: Config) -> Nat:
  match cfg:
    case Config{_, amin, _, _, _}:
      amin

def cfg_agg_max(cfg: Config) -> Nat:
  match cfg:
    case Config{_, _, amax, _, _}:
      amax

def cfg_conf_min(cfg: Config) -> Nat:
  match cfg:
    case Config{_, _, _, cmin, _}:
      cmin

def cfg_conf_max(cfg: Config) -> Nat:
  match cfg:
    case Config{_, _, _, _, cmax}:
      cmax

def in_range(+x: Nat, lo: Nat, hi: Nat) -> Bool:
  Bool.and(Nat.is_ge(x, lo), Nat.is_le(x, hi))

def branch_conf(is_c: Bool) -> Bucket:
  match is_c:
    case True{}:
      Confirmed{}
    case False{}:
      Unclassified{}

def branch_agg(is_a: Bool, is_c: Bool) -> Bucket:
  match is_a:
    case True{}:
      Aggressive{}
    case False{}:
      branch_conf(is_c)

def branch_hist(is_h: Bool, is_a: Bool, is_c: Bool) -> Bucket:
  match is_h:
    case True{}:
      Historical{}
    case False{}:
      branch_agg(is_a, is_c)

# Matches DivergenceDetectorService._classify_pivots (divergence_detector.py:157-163)
def classify_pivot(+cfg: Config, +rc: Nat) -> Bucket:
  match cfg:
    case Config{lw, amin, amax, cmin, cmax}:
      branch_hist(
        Nat.is_ge(rc, lw),
        in_range(rc, amin, amax),
        in_range(rc, cmin, cmax)
      )

# Non-overlapping, ordered confirmation windows:
# agg_min <= agg_max < conf_min <= conf_max < left_window
def valid_config(cfg: Config) -> Bool:
  match cfg:
    case Config{lw, +amin, +amax, +cmin, +cmax}:
      Bool.and(
        Nat.is_le(amin, amax),
        Bool.and(
          Nat.is_lt(amax, cmin),
          Bool.and(
            Nat.is_le(cmin, cmax),
            Nat.is_lt(cmax, lw)
          )
        )
      )

# StockHub default config (divergence_detector.py:13-17):
# left_window=5, agg=0..1, conf=2..5 (bug: conf_max == left_window)
def default_config() -> Config:
  Config{5n, 0n, 1n, 2n, 5n}

# Repaired non-overlapping config: conf_max=4 < left_window=5
def fixed_config() -> Config:
  Config{5n, 0n, 1n, 2n, 4n}

# Earliest bar index at which a pivot at p2 with right_count future bars is observable;
# matches _build_confirmed_event (divergence_detector.py:167-208) confirming bar p2_index + confirmation_degree
def confirm_idx(p2: Nat, right_count: Nat) -> Nat:
  Nat.add(p2, right_count)
