import Base
import ./LAWS.bend as L
import ./kernel.bend as K

# --- Helper absurdity, boolean, and Nat order lemmas ---

def bool_disc(b: Bool) -> Type:
  match b:
    case False{}:
      Unit
    case True{}:
      Empty

def bool_false_ne_true(e: {False{} == True{} : Bool}) -> Empty:
  %e : bool_disc(_)
  Unit{}

def bucket_disc(b: K.Bucket) -> Type:
  match b:
    case K.Historical{}:
      Unit
    case K.Aggressive{}:
      Empty
    case K.Confirmed{}:
      Empty
    case K.Unclassified{}:
      Empty

def bucket_hist_ne_conf(e: {K.Historical{} == K.Confirmed{} : K.Bucket}) -> Empty:
  %e : bucket_disc(_)
  Unit{}

def dup_bool_true(
  x: Bool,
  e: {x == True{} : Bool}
) -> {x == True{} : Bool} & {x == True{} : Bool}:
  match x:
    case True{}:
      ({==}, {==})
    case False{}:
      Empty.absurd(
        {False{} == True{} : Bool} & {False{} == True{} : Bool},
        bool_false_ne_true(e)
      )

def bool_and_split(
  a: Bool,
  b: Bool,
  e: {Bool.and(a, b) == True{} : Bool}
) -> {a == True{} : Bool} & {b == True{} : Bool}:
  match a:
    case True{}:
      ({==}, e)
    case False{}:
      Empty.absurd(
        {False{} == True{} : Bool} & {b == True{} : Bool},
        bool_false_ne_true(e)
      )

def bool_and_false_r(a: Bool) -> {Bool.and(a, False{}) == False{} : Bool}:
  match a:
    case True{}:
      {==}
    case False{}:
      {==}

def nat_lt_zero_absurd(y: Nat, e: {Nat.is_lt(y, 0n) == True{} : Bool}) -> Empty:
  match y:
    case 0n:
      bool_false_ne_true(e)
    case 1n+_:
      bool_false_ne_true(e)

def nat_le_lt_not_ge(
  x: Nat,
  y: Nat,
  z: Nat,
  h1: {Nat.is_le(x, y) == True{} : Bool},
  h2: {Nat.is_lt(y, z) == True{} : Bool}
) -> {Nat.is_ge(x, z) == False{} : Bool}:
  match x y z:
    case 0n yp 0n:
      Empty.absurd({True{} == False{} : Bool}, nat_lt_zero_absurd(yp, h2))
    case 0n _ 1n+_:
      {==}
    case 1n+xp 0n zp:
      Empty.absurd({Nat.is_ge(1n+xp, zp) == False{} : Bool}, bool_false_ne_true(h1))
    case 1n+xp 1n+_ 0n:
      Empty.absurd({Nat.is_ge(1n+xp, 0n) == False{} : Bool}, bool_false_ne_true(h2))
    case 1n+xp 1n+yp 1n+zp:
      nat_le_lt_not_ge(xp, yp, zp, h1, h2)

def nat_lt_ge_not_le(
  a: Nat,
  b: Nat,
  c: Nat,
  h1: {Nat.is_lt(a, b) == True{} : Bool},
  h2: {Nat.is_ge(c, b) == True{} : Bool}
) -> {Nat.is_le(c, a) == False{} : Bool}:
  match a b c:
    case 0n 0n cp:
      Empty.absurd({Nat.is_le(cp, 0n) == False{} : Bool}, bool_false_ne_true(h1))
    case 0n 1n+_ 0n:
      Empty.absurd({True{} == False{} : Bool}, bool_false_ne_true(h2))
    case 0n 1n+_ 1n+_:
      {==}
    case 1n+ap 0n cp:
      Empty.absurd({Nat.is_le(cp, 1n+ap) == False{} : Bool}, bool_false_ne_true(h1))
    case 1n+ap 1n+_ 0n:
      Empty.absurd({Nat.is_le(0n, 1n+ap) == False{} : Bool}, bool_false_ne_true(h2))
    case 1n+ap 1n+bp 1n+cp:
      nat_lt_ge_not_le(ap, bp, cp, h1, h2)

def nat_lt_le_trans(
  a: Nat,
  b: Nat,
  c: Nat,
  h1: {Nat.is_lt(a, b) == True{} : Bool},
  h2: {Nat.is_le(b, c) == True{} : Bool}
) -> {Nat.is_lt(a, c) == True{} : Bool}:
  match a b c:
    case 0n 0n cp:
      Empty.absurd({Nat.is_lt(0n, cp) == True{} : Bool}, bool_false_ne_true(h1))
    case 0n 1n+_ 0n:
      Empty.absurd({False{} == True{} : Bool}, bool_false_ne_true(h2))
    case 0n 1n+_ 1n+_:
      {==}
    case 1n+ap 0n cp:
      Empty.absurd({Nat.is_lt(1n+ap, cp) == True{} : Bool}, bool_false_ne_true(h1))
    case 1n+ap 1n+_ 0n:
      Empty.absurd({False{} == True{} : Bool}, bool_false_ne_true(h2))
    case 1n+ap 1n+bp 1n+cp:
      nat_lt_le_trans(ap, bp, cp, h1, h2)

def nat_lt_trans(
  a: Nat,
  b: Nat,
  c: Nat,
  h1: {Nat.is_lt(a, b) == True{} : Bool},
  h2: {Nat.is_lt(b, c) == True{} : Bool}
) -> {Nat.is_lt(a, c) == True{} : Bool}:
  match a b c:
    case 0n 0n cp:
      Empty.absurd({Nat.is_lt(0n, cp) == True{} : Bool}, bool_false_ne_true(h1))
    case 0n 1n+_ 0n:
      Empty.absurd({False{} == True{} : Bool}, bool_false_ne_true(h2))
    case 0n 1n+_ 1n+_:
      {==}
    case 1n+ap 0n cp:
      Empty.absurd({Nat.is_lt(1n+ap, cp) == True{} : Bool}, bool_false_ne_true(h1))
    case 1n+ap 1n+_ 0n:
      Empty.absurd({False{} == True{} : Bool}, bool_false_ne_true(h2))
    case 1n+ap 1n+bp 1n+cp:
      nat_lt_trans(ap, bp, cp, h1, h2)

# --- Unpackers (match on pair parameters, never computed values) ---

def unpack_valid_3(
  -lw: Nat,
  -amax: Nat,
  -cmin: Nat,
  -cmax: Nat,
  p3: {Nat.is_le(cmin, cmax) == True{} : Bool} & {Nat.is_lt(cmax, lw) == True{} : Bool},
  h_amax_lt_cmin: {Nat.is_lt(amax, cmin) == True{} : Bool}
) -> {Nat.is_lt(amax, cmin) == True{} : Bool} & {Nat.is_le(cmin, cmax) == True{} : Bool} & {Nat.is_lt(cmax, lw) == True{} : Bool}:
  (h_cmin_le_cmax, h_cmax_lt_lw) = p3
  (h_amax_lt_cmin, (h_cmin_le_cmax, h_cmax_lt_lw))

def unpack_valid_2(
  +lw: Nat,
  +amax: Nat,
  +cmin: Nat,
  +cmax: Nat,
  p2: {Nat.is_lt(amax, cmin) == True{} : Bool} & {Bool.and(Nat.is_le(cmin, cmax), Nat.is_lt(cmax, lw)) == True{} : Bool}
) -> {Nat.is_lt(amax, cmin) == True{} : Bool} & {Nat.is_le(cmin, cmax) == True{} : Bool} & {Nat.is_lt(cmax, lw) == True{} : Bool}:
  (h_amax_lt_cmin, rest2) = p2
  unpack_valid_3(
    lw, amax, cmin, cmax,
    bool_and_split(Nat.is_le(cmin, cmax), Nat.is_lt(cmax, lw), rest2),
    h_amax_lt_cmin
  )

def unpack_valid_1(
  +lw: Nat,
  -amin: Nat,
  +amax: Nat,
  +cmin: Nat,
  +cmax: Nat,
  p1: {Nat.is_le(amin, amax) == True{} : Bool} & {Bool.and(Nat.is_lt(amax, cmin), Bool.and(Nat.is_le(cmin, cmax), Nat.is_lt(cmax, lw))) == True{} : Bool}
) -> {Nat.is_lt(amax, cmin) == True{} : Bool} & {Nat.is_le(cmin, cmax) == True{} : Bool} & {Nat.is_lt(cmax, lw) == True{} : Bool}:
  (_, rest1) = p1
  unpack_valid_2(
    lw, amax, cmin, cmax,
    bool_and_split(Nat.is_lt(amax, cmin), Bool.and(Nat.is_le(cmin, cmax), Nat.is_lt(cmax, lw)), rest1)
  )

def confirmed_finish(
  +lw: Nat,
  +amin: Nat,
  +amax: Nat,
  +cmin: Nat,
  +cmax: Nat,
  +rc: Nat,
  dup_ge: {Nat.is_ge(rc, cmin) == True{} : Bool} & {Nat.is_ge(rc, cmin) == True{} : Bool},
  dup_le: {Nat.is_le(rc, cmax) == True{} : Bool} & {Nat.is_le(rc, cmax) == True{} : Bool},
  h_amax_lt_cmin: {Nat.is_lt(amax, cmin) == True{} : Bool},
  h_cmax_lt_lw: {Nat.is_lt(cmax, lw) == True{} : Bool}
) -> {K.branch_hist(Nat.is_ge(rc, lw), K.in_range(rc, amin, amax), K.in_range(rc, cmin, cmax)) == K.Confirmed{} : K.Bucket}:
  (h_rc_ge_1, h_rc_ge_2) = dup_ge
  (h_rc_le_1, h_rc_le_2) = dup_le
  h_not_hist  = nat_le_lt_not_ge(rc, cmax, lw, h_rc_le_1, h_cmax_lt_lw)
  h_not_agg_r = nat_lt_ge_not_le(amax, cmin, rc, h_amax_lt_cmin, h_rc_ge_1)
  h_not_agg   = Equal.trans(
    Bool,
    K.in_range(rc, amin, amax),
    Bool.and(Nat.is_ge(rc, amin), False{}),
    False{},
    Equal.cong(
      Bool,
      Bool,
      b => Bool.and(Nat.is_ge(rc, amin), b),
      Nat.is_le(rc, amax),
      False{},
      h_not_agg_r
    ),
    bool_and_false_r(Nat.is_ge(rc, amin))
  )
  %Equal.sym(Bool, Nat.is_ge(rc, lw), False{}, h_not_hist) : {K.branch_hist(_, K.in_range(rc, amin, amax), Bool.and(Nat.is_ge(rc, cmin), Nat.is_le(rc, cmax))) == K.Confirmed{} : K.Bucket}
  %Equal.sym(Bool, K.in_range(rc, amin, amax), False{}, h_not_agg) : {K.branch_hist(False{}, _, Bool.and(Nat.is_ge(rc, cmin), Nat.is_le(rc, cmax))) == K.Confirmed{} : K.Bucket}
  %Equal.sym(Bool, Nat.is_ge(rc, cmin), True{}, h_rc_ge_2) : {K.branch_hist(False{}, False{}, Bool.and(_, Nat.is_le(rc, cmax))) == K.Confirmed{} : K.Bucket}
  %Equal.sym(Bool, Nat.is_le(rc, cmax), True{}, h_rc_le_2) : {K.branch_hist(False{}, False{}, Bool.and(True{}, _)) == K.Confirmed{} : K.Bucket}
  {==}

def confirmed_unpack(
  +lw: Nat,
  +amin: Nat,
  +amax: Nat,
  +cmin: Nat,
  +cmax: Nat,
  +rc: Nat,
  p_v: {Nat.is_lt(amax, cmin) == True{} : Bool} & {Nat.is_le(cmin, cmax) == True{} : Bool} & {Nat.is_lt(cmax, lw) == True{} : Bool},
  p_r: {Nat.is_ge(rc, cmin) == True{} : Bool} & {Nat.is_le(rc, cmax) == True{} : Bool}
) -> {K.branch_hist(Nat.is_ge(rc, lw), K.in_range(rc, amin, amax), K.in_range(rc, cmin, cmax)) == K.Confirmed{} : K.Bucket}:
  (h_amax_lt_cmin, p_v2) = p_v
  (_, h_cmax_lt_lw)      = p_v2
  (h_rc_ge, h_rc_le)     = p_r
  confirmed_finish(
    lw, amin, amax, cmin, cmax, rc,
    dup_bool_true(Nat.is_ge(rc, cmin), h_rc_ge),
    dup_bool_true(Nat.is_le(rc, cmax), h_rc_le),
    h_amax_lt_cmin, h_cmax_lt_lw
  )

def aggressive_finish(
  +lw: Nat,
  +amin: Nat,
  +amax: Nat,
  +cmin: Nat,
  +cmax: Nat,
  +rc: Nat,
  p_r1: {Nat.is_ge(rc, amin) == True{} : Bool} & {Nat.is_le(rc, amax) == True{} : Bool},
  r2: {K.in_range(rc, amin, amax) == True{} : Bool},
  h_amax_lt_lw: {Nat.is_lt(amax, lw) == True{} : Bool}
) -> {K.branch_hist(Nat.is_ge(rc, lw), K.in_range(rc, amin, amax), K.in_range(rc, cmin, cmax)) == K.Aggressive{} : K.Bucket}:
  (_, h_rc_le_amax) = p_r1
  h_not_hist        = nat_le_lt_not_ge(rc, amax, lw, h_rc_le_amax, h_amax_lt_lw)
  %Equal.sym(Bool, Nat.is_ge(rc, lw), False{}, h_not_hist) : {K.branch_hist(_, K.in_range(rc, amin, amax), K.in_range(rc, cmin, cmax)) == K.Aggressive{} : K.Bucket}
  %Equal.sym(Bool, K.in_range(rc, amin, amax), True{}, r2) : {K.branch_hist(False{}, _, K.in_range(rc, cmin, cmax)) == K.Aggressive{} : K.Bucket}
  {==}

def aggressive_unpack(
  +lw: Nat,
  +amin: Nat,
  +amax: Nat,
  +cmin: Nat,
  +cmax: Nat,
  +rc: Nat,
  p_v: {Nat.is_lt(amax, cmin) == True{} : Bool} & {Nat.is_le(cmin, cmax) == True{} : Bool} & {Nat.is_lt(cmax, lw) == True{} : Bool},
  p_dup_r: {K.in_range(rc, amin, amax) == True{} : Bool} & {K.in_range(rc, amin, amax) == True{} : Bool}
) -> {K.branch_hist(Nat.is_ge(rc, lw), K.in_range(rc, amin, amax), K.in_range(rc, cmin, cmax)) == K.Aggressive{} : K.Bucket}:
  (h_amax_lt_cmin, p_v2)         = p_v
  (h_cmin_le_cmax, h_cmax_lt_lw) = p_v2
  (r1, r2)                       = p_dup_r
  h_amax_lt_cmax = nat_lt_le_trans(amax, cmin, cmax, h_amax_lt_cmin, h_cmin_le_cmax)
  h_amax_lt_lw   = nat_lt_trans(amax, cmax, lw, h_amax_lt_cmax, h_cmax_lt_lw)
  aggressive_finish(
    lw, amin, amax, cmin, cmax, rc,
    bool_and_split(Nat.is_ge(rc, amin), Nat.is_le(rc, amax), r1),
    r2,
    h_amax_lt_lw
  )

# --- Proofs of LAWS.bend ---

def L.default_shadows_conf_max():
  {==}

def L.default_conf_max_unreached():
  e => bucket_hist_ne_conf(e)

def L.historical_above_window(cfg, rc, e):
  match cfg:
    case K.Config{+lw, +amin, +amax, +cmin, +cmax}:
      %Equal.sym(Bool, Nat.is_ge(rc, lw), True{}, e) : {K.branch_hist(_, K.in_range(rc, amin, amax), K.in_range(rc, cmin, cmax)) == K.Historical{} : K.Bucket}
      {==}

def L.confirmed_reachable_when_valid(cfg, rc, v, r):
  match cfg:
    case K.Config{+lw, +amin, +amax, +cmin, +cmax}:
      confirmed_unpack(
        lw, amin, amax, cmin, cmax, rc,
        unpack_valid_1(
          lw, amin, amax, cmin, cmax,
          bool_and_split(
            Nat.is_le(amin, amax),
            Bool.and(Nat.is_lt(amax, cmin), Bool.and(Nat.is_le(cmin, cmax), Nat.is_lt(cmax, lw))),
            v
          )
        ),
        bool_and_split(Nat.is_ge(rc, cmin), Nat.is_le(rc, cmax), r)
      )

def L.aggressive_reachable_when_valid(cfg, rc, v, r):
  match cfg:
    case K.Config{+lw, +amin, +amax, +cmin, +cmax}:
      aggressive_unpack(
        lw, amin, amax, cmin, cmax, rc,
        unpack_valid_1(
          lw, amin, amax, cmin, cmax,
          bool_and_split(
            Nat.is_le(amin, amax),
            Bool.and(Nat.is_lt(amax, cmin), Bool.and(Nat.is_le(cmin, cmax), Nat.is_lt(cmax, lw))),
            v
          )
        ),
        dup_bool_true(K.in_range(rc, amin, amax), r)
      )

def L.lookahead_ge_pivot(p2, r):
  match p2:
    case 0n:
      match r:
        case 0n:
          {==}
        case 1n+_:
          {==}
    case 1n+pp:
      L.lookahead_ge_pivot(pp, r)

def L.lookahead_strict_future(p2, k):
  match p2:
    case 0n:
      {==}
    case 1n+pp:
      L.lookahead_strict_future(pp, k)
