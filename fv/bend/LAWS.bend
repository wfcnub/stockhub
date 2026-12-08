import Base
import ./kernel.bend as K

# 1. StockHub default config is valid and its upper confirmed boundary (right_count = 4)
#    reaches Confirmed instead of being shadowed by Historical (#51 fixed).
law default_config_is_valid:
  {K.valid_config(K.default_config()) == True{} : Bool}

law default_conf_max_reaches_confirmed:
  {K.classify_pivot(K.default_config(), K.cfg_conf_max(K.default_config())) == K.Confirmed{} : K.Bucket}

# 2. Any candidate with right_count >= left_window classifies as Historical.
law historical_above_window:
  for +cfg: K.Config
  for +rc: Nat
  for e: {Nat.is_ge(rc, K.cfg_left(cfg)) == True{} : Bool}
  {K.classify_pivot(cfg, rc) == K.Historical{} : K.Bucket}

# 3. Under any valid non-overlapping config, every right_count in [conf_min, conf_max]
#    is reachable and classifies as Confirmed (never shadowed by Historical or Aggressive).
law confirmed_reachable_when_valid:
  for +cfg: K.Config
  for +rc: Nat
  for v: {K.valid_config(cfg) == True{} : Bool}
  for r: {K.in_range(rc, K.cfg_conf_min(cfg), K.cfg_conf_max(cfg)) == True{} : Bool}
  {K.classify_pivot(cfg, rc) == K.Confirmed{} : K.Bucket}

# 4. Under any valid non-overlapping config, every right_count in [agg_min, agg_max]
#    classifies as Aggressive.
law aggressive_reachable_when_valid:
  for +cfg: K.Config
  for +rc: Nat
  for v: {K.valid_config(cfg) == True{} : Bool}
  for r: {K.in_range(rc, K.cfg_agg_min(cfg), K.cfg_agg_max(cfg)) == True{} : Bool}
  {K.classify_pivot(cfg, rc) == K.Aggressive{} : K.Bucket}

# 5. Look-ahead causality:
#    (a) confirmation bar index is never before the pivot bar p2;
#    (b) whenever right_count >= 1 (1n+k), confirmation requires strictly future bars (> p2).
law lookahead_ge_pivot:
  for p2: Nat
  for r: Nat
  {Nat.is_ge(K.confirm_idx(p2, r), p2) == True{} : Bool}

law lookahead_strict_future:
  for p2: Nat
  for k: Nat
  {Nat.is_gt(K.confirm_idx(p2, 1n+k), p2) == True{} : Bool}
