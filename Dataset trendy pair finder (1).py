"""
TRENDPULSE H4 SCANNER & MANUAL REVIEW GENERATOR (v3)
- Exact TradingView TrendPulse EMA/ATR Latch + Williams Fractals (n=5)
- 3-State Anti-Sideways Filter: ACTIVE -> PAUSED (12 bars stuck) -> BREAKOUT (4H close beyond swing fractal)
- 3-Factor Scoring (EMA Slope + Market Structure + Duration) + Non-Currency Head Start
- 7:30 AM IST Morning Pick — ZERO LOOKAHEAD: scores the last H4 bar CLOSED by 7:30 AM, evaluates 07:30–21:00 IST on 1H bars
- Top-5 Correlated Currency Cap + Crypto Cap (max 1 crypto/altcoin in Top 5)
- Outputs: Terminal Top 5 + Overview Box + Backtest Stats + Paused Watchlist + CSV Review Sheet + Interactive TradingView HTML Viewer
"""

import warnings
warnings.filterwarnings("ignore")

import json
import numpy as np
import pandas as pd
import yfinance as yf

# ==============================================================================
# 🎛️  PARAMETER CONTROL PANEL  (EDIT EVERYTHING HERE — NO NEED TO TOUCH BELOW)
# ==============================================================================

# 1. TRENDPULSE INDICATOR SETTINGS (Matches your TradingView Pine Script)
FAST_EMA_PERIOD         = 10     # Orange EMA
SLOW_EMA_PERIOD         = 20     # Red EMA
MIN_BARS_AFTER_CROSS    = 10     # Min 4H bars after crossover before stretch activates
ATR_PERIOD              = 14     # Wilder's RMA ATR (matches TradingView ta.atr)
ATR_MULTIPLIER          = 2.0    # Min ATR move from crossover price to latch trend
FRACTAL_PERIODS         = 5      # Williams Fractal lookback/lookforward (n=5)

# 2. SIDEWAYS PAUSE & STRUCTURE BREAKOUT RULES
STAGNATION_BARS         = 12     # H4 bars without a new extreme -> flips to PAUSED (Sideways)
BREAKOUT_REQUIRES_CLOSE = True   # True = 4H candle CLOSE beyond swing fractal to re-activate
BREAKOUT_BOOST_BARS     = 3      # How many H4 bars a fresh breakout keeps its bonus
BREAKOUT_BONUS_PTS      = 12.0   # Extra points added on a fresh breakout from PAUSED

# 3. SCORING WEIGHTS (Should sum to 100)
WEIGHT_EMA_SLOPE        = 50.0   # Active trend speed (ATR-normalized EMA move)
WEIGHT_STRUCTURE        = 30.0   # Fractal HH/HL or LH/LL + active breakout alignment
WEIGHT_DURATION         = 20.0   # Proven trend length (capped plateau, never penalizes long trends)

# 4. SCORING CALIBRATION KNOBS
SLOPE_LOOKBACK_BARS     = 6      # 6 H4 bars = last 24 hours of EMA velocity
SLOPE_FULL_SCORE_ATR    = 1.25   # EMA move >= 1.25 ATR over lookback gets full 100% slope score
DURATION_PLATEAU_BARS   = 15     # Trend strength >= 15 bars gets full duration score (stays max forever)
SCORE_CAP               = 115.0  # Max total score (raised from 100 so bonuses actually differentiate)

# 5. ASSET PRIORITY & CORRELATION CAP
NON_CURRENCY_BONUS_PTS  = 0.0    # Small head start for Metals, Energy, Crypto, Altcoins
MAX_SAME_CURRENCY_TOP_N = 2      # Max FX pairs sharing a currency (e.g. max 2 JPY or 2 USD pairs)
MAX_CRYPTO_TOP_N        = 1      # Max crypto/altcoin pairs in Top N (so BTC+ETH don't eat both slots)
TOP_N_PER_DAY           = 5      # Number of top pairs to shortlist for manual review
EXCLUDE_WEEKENDS        = True   # Skip Saturday/Sunday from backtest and daily snapshots

# 6. DATA & BACKTEST WINDOW
DATA_PERIOD             = "720d" # Use "180d" for fast 1-month tests, or "720d" for a full year
REVIEW_DAYS             = 360    # Number of recent trading days to include in CSV & HTML viewer
TARGET_IST_HOUR         = 7      # Daily snapshot hour in IST (7 = 07:30 AM IST pre-London; None = best bar)
TARGET_IST_MINUTE       = 30     # Daily snapshot minute in IST (30 = 07:30 AM IST)
WIN_ATR_MULTIPLE        = 0.95   # ATR multiple for win condition (price must move this many ATR in trend dir during the day)
BACKTEST_EXIT_IST_HOUR  = 21     # Latest IST hour to count for intraday win check (9 PM IST cutoff)

# 7. WATCHLIST UNIVERSE (pruned — removed chronic <30% chop pairs)
UNIVERSE = {
    # Commodities & Metals (Non-Currency)
    "GOLD":      ("GC=F",       "Commodities"),
    "COPPER":    ("HG=F",       "Commodities"),
    # Energy (Non-Currency)
    "BRENT_OIL": ("BZ=F",       "Energy"),
    # FX Majors (7)
    "EURUSD":    ("EURUSD=X",   "FX Major"),
    "GBPUSD":    ("GBPUSD=X",   "FX Major"),
    "USDJPY":    ("JPY=X",      "FX Major"),
    "USDCAD":    ("CAD=X",      "FX Major"),
    "AUDUSD":    ("AUDUSD=X",   "FX Major"),
    "NZDUSD":    ("NZDUSD=X",   "FX Major"),
    "USDCHF":    ("CHF=X",      "FX Major"),
    # FX Crosses (pruned — removed AUDNZD, AUDCAD, AUDCHF, CADCHF, GBPNZD, GBPJPY, NZDCAD, NZDCHF)
    "EURGBP":    ("EURGBP=X",   "FX Cross"),
    "EURJPY":    ("EURJPY=X",   "FX Cross"),
    "EURAUD":    ("EURAUD=X",   "FX Cross"),
    "EURNZD":    ("EURNZD=X",   "FX Cross"),
    "EURCAD":    ("EURCAD=X",   "FX Cross"),
    "EURCHF":    ("EURCHF=X",   "FX Cross"),
    "GBPAUD":    ("GBPAUD=X",   "FX Cross"),
    "GBPCAD":    ("GBPCAD=X",   "FX Cross"),
    "GBPCHF":    ("GBPCHF=X",   "FX Cross"),
    "AUDJPY":    ("AUDJPY=X",   "FX Cross"),
    "NZDJPY":    ("NZDJPY=X",   "FX Cross"),
    "CADJPY":    ("CADJPY=X",   "FX Cross"),
    "CHFJPY":    ("CHFJPY=X",   "FX Cross"),
    # Crypto & Altcoins (Non-Currency)
    "BTCUSD":    ("BTC-USD",    "Crypto"),
    "ETHUSD":    ("ETH-USD",    "Crypto"),
    "XRPUSD":    ("XRP-USD",    "Altcoin"),
    "LINKUSD":   ("LINK-USD",   "Altcoin"),
}

# ==============================================================================
# ⚙️  CORE ENGINE (NO EDITS NEEDED FOR NORMAL TRIAL & ERROR)
# ==============================================================================

def compute_williams_fractals(highs: np.ndarray, lows: np.ndarray, n: int):
    """
    Exact Pine Script Williams Fractals port (zero lookahead).
    At bar idx, confirms whether bar p = idx - n was an up or down fractal.
    Returns:
      conf_up[idx]   = price of up-fractal confirmed AT bar idx (else nan)
      conf_down[idx] = price of down-fractal confirmed AT bar idx (else nan)
      plot_up[p]     = True if bar p should display an up triangle (matches offset=-n)
      plot_down[p]   = True if bar p should display a down triangle (matches offset=-n)
    """
    length = len(highs)
    conf_up = np.full(length, np.nan)
    conf_down = np.full(length, np.nan)
    plot_up = np.zeros(length, dtype=bool)
    plot_down = np.zeros(length, dtype=bool)

    min_idx = 2 * n + 4
    for idx in range(min_idx, length):
        p = idx - n
        hp = highs[p]
        lp = lows[p]

        # Right side (bars after candidate peak up to current bar idx)
        up_down_front = np.all(highs[p + 1 : p + n + 1] < hp)
        if up_down_front:
            f0 = np.all(highs[p - n : p] < hp)
            f1 = (highs[p - 1] <= hp) and np.all(highs[p - n - 1 : p - 1] < hp)
            f2 = np.all(highs[p - 2 : p] <= hp) and np.all(highs[p - n - 2 : p - 2] < hp)
            f3 = np.all(highs[p - 3 : p] <= hp) and np.all(highs[p - n - 3 : p - 3] < hp)
            f4 = np.all(highs[p - 4 : p] <= hp) and np.all(highs[p - n - 4 : p - 4] < hp)
            if f0 or f1 or f2 or f3 or f4:
                conf_up[idx] = hp
                plot_up[p] = True

        down_down_front = np.all(lows[p + 1 : p + n + 1] > lp)
        if down_down_front:
            d0 = np.all(lows[p - n : p] > lp)
            d1 = (lows[p - 1] >= lp) and np.all(lows[p - n - 1 : p - 1] > lp)
            d2 = np.all(lows[p - 2 : p] >= lp) and np.all(lows[p - n - 2 : p - 2] > lp)
            d3 = np.all(lows[p - 3 : p] >= lp) and np.all(lows[p - n - 3 : p - 3] > lp)
            d4 = np.all(lows[p - 4 : p] >= lp) and np.all(lows[p - n - 4 : p - 4] > lp)
            if d0 or d1 or d2 or d3 or d4:
                conf_down[idx] = lp
                plot_down[p] = True

    return conf_up, conf_down, plot_up, plot_down


def analyze_pair(name: str, ticker: str, category: str):
    try:
        raw = yf.download(ticker, period=DATA_PERIOD, interval="1h", auto_adjust=True, progress=False, threads=False)
        if raw is None or len(raw) < 200:
            return None
        if isinstance(raw.columns, pd.MultiIndex):
            raw.columns = raw.columns.droplevel(1)

        idx_utc = raw.index.tz_localize("UTC") if raw.index.tz is None else raw.index.tz_convert("UTC")
        raw["UTC_Dt"] = idx_utc.tz_localize(None)
        raw.index = idx_utc.tz_convert("America/New_York").tz_localize(None)
        raw = raw[~raw.index.duplicated(keep="first")][["UTC_Dt", "Open", "High", "Low", "Close"]].dropna().sort_index()

        # Cleaned 1H DataFrame in IST for accurate 07:30–21:00 IST intraday backtesting
        h1_df = raw[["UTC_Dt", "Open", "High", "Low", "Close"]].copy().reset_index(drop=True)
        h1_df["IST_Dt"] = h1_df["UTC_Dt"] + pd.Timedelta(hours=5, minutes=30)
        h1_df["IST_Close_Dt"] = h1_df["IST_Dt"] + pd.Timedelta(hours=1)
        h1_df["IST_Date"] = h1_df["IST_Dt"].dt.strftime("%Y-%m-%d")
        h1_df = h1_df.sort_values("IST_Dt").reset_index(drop=True)

        # Resample to H4
        h4 = raw.resample("4h", offset="2h").agg(
            UTC_Dt=("UTC_Dt", "first"),
            Open=("Open", "first"),
            High=("High", "max"),
            Low=("Low", "min"),
            Close=("Close", "last"),
            n_bars=("Close", "count"),
        )
        df = h4[h4["n_bars"] >= 3].reset_index(drop=True)
        if len(df) < 80:
            return None

        df["IST_Dt"] = df["UTC_Dt"] + pd.Timedelta(hours=5, minutes=30)
        df["IST_Close_Dt"] = df["IST_Dt"] + pd.Timedelta(hours=4)
        df["IST_Date"] = df["IST_Dt"].dt.strftime("%Y-%m-%d")
        df["ist_unix"] = ((df["IST_Dt"] - pd.Timestamp("1970-01-01")) // pd.Timedelta("1s")).astype(int)

        # EMAs & TradingView-style Wilder's RMA ATR
        df["EMA_Fast"] = df["Close"].ewm(span=FAST_EMA_PERIOD, adjust=False).mean()
        df["EMA_Slow"] = df["Close"].ewm(span=SLOW_EMA_PERIOD, adjust=False).mean()

        tr = np.maximum(
            df["High"] - df["Low"],
            np.maximum(
                (df["High"] - df["Close"].shift(1)).abs(),
                (df["Low"] - df["Close"].shift(1)).abs(),
            ),
        )
        df["ATR"] = tr.ewm(alpha=1.0 / ATR_PERIOD, adjust=False).mean() + 1e-10

        closes = df["Close"].values
        highs = df["High"].values
        lows = df["Low"].values
        ef = df["EMA_Fast"].values
        es = df["EMA_Slow"].values
        atrs = df["ATR"].values
        n = len(df)

        conf_up, conf_down, plot_up, plot_down = compute_williams_fractals(highs, lows, FRACTAL_PERIODS)
        df["Plot_Up_Fractal"] = plot_up
        df["Plot_Down_Fractal"] = plot_down

        # Output arrays
        out_dir = np.zeros(n, dtype=int)          # +1 bull, -1 bear, 0 neutral
        out_strength = np.zeros(n, dtype=int)     # TrendPulse bar count
        out_state = ["NEUTRAL"] * n               # NEUTRAL | ACTIVE | PAUSED | BREAKOUT
        out_bars_stuck = np.zeros(n, dtype=int)   # Bars since last new extreme
        out_slope_score = np.zeros(n)
        out_struct_score = np.zeros(n)
        out_dur_score = np.zeros(n)
        out_bonus_pts = np.zeros(n)
        out_total_score = np.zeros(n)
        out_bo_level = np.full(n, np.nan)

        # TrendPulse state variables
        bars_since_bull = None
        bars_since_bear = None
        bull_cross_price = None
        bear_cross_price = None
        bull_violated = False
        bear_violated = False
        bull_active = False
        bear_active = False
        trend_strength = 0

        # Anti-sideways & breakout tracking
        trend_extreme = np.nan
        bars_since_extreme = 0
        is_paused = False
        breakout_level = np.nan
        breakout_countdown = 0

        # Rolling fractal memory
        last_h1, last_h2 = np.nan, np.nan
        last_l1, last_l2 = np.nan, np.nan
        trend_best_up_frac = np.nan
        trend_best_down_frac = np.nan

        is_non_currency = category not in ("FX Major", "FX Cross")
        asset_bonus = NON_CURRENCY_BONUS_PTS if is_non_currency else 0.0

        for i in range(1, n):
            c, prev_c = closes[i], closes[i - 1]
            h, l = highs[i], lows[i]
            f_ema, s_ema, prev_s_ema = ef[i], es[i], es[i - 1]
            atr = atrs[i]

            # Update confirmed fractals (known as of bar i)
            if not np.isnan(conf_up[i]):
                last_h2, last_h1 = last_h1, conf_up[i]
            if not np.isnan(conf_down[i]):
                last_l2, last_l1 = last_l1, conf_down[i]

            # --- A. EXACT TRENDPULSE LOGIC ---
            bull_cross = (c > s_ema) and (prev_c <= prev_s_ema)
            bear_cross = (c < s_ema) and (prev_c >= prev_s_ema)

            if bull_cross:
                bars_since_bull = 0
                bars_since_bear = None
                bull_cross_price = c
                bear_cross_price = None
                bull_violated = False
                bear_violated = False
            elif bear_cross:
                bars_since_bear = 0
                bars_since_bull = None
                bear_cross_price = c
                bull_cross_price = None
                bear_violated = False
                bull_violated = False
            elif bars_since_bull is not None:
                bars_since_bull += 1
                if c < s_ema:
                    bull_violated = True
            elif bars_since_bear is not None:
                bars_since_bear += 1
                if c > s_ema:
                    bear_violated = True

            atr_thresh = atr * ATR_MULTIPLIER
            bull_stretch = (
                bars_since_bull is not None
                and bars_since_bull >= MIN_BARS_AFTER_CROSS
                and f_ema > s_ema
                and bull_cross_price is not None
                and (c - bull_cross_price) >= atr_thresh
                and not bull_violated
            )
            bear_stretch = (
                bars_since_bear is not None
                and bars_since_bear >= MIN_BARS_AFTER_CROSS
                and f_ema < s_ema
                and bear_cross_price is not None
                and (bear_cross_price - c) >= atr_thresh
                and not bear_violated
            )

            prev_bull_active = bull_active
            prev_bear_active = bear_active

            if bull_stretch and not bull_active:
                bull_active = True
            if bull_violated or bear_cross:
                bull_active = False

            if bear_stretch and not bear_active:
                bear_active = True
            if bear_violated or bull_cross:
                bear_active = False

            if not bull_active and not bear_active:
                trend_strength = 0
                trend_extreme = np.nan
                bars_since_extreme = 0
                is_paused = False
                breakout_level = np.nan
                breakout_countdown = 0
                trend_best_up_frac = np.nan
                trend_best_down_frac = np.nan
                continue

            trend_strength += 1
            d = 1 if bull_active else -1
            out_dir[i] = d
            out_strength[i] = trend_strength

            # Reset extreme tracking on brand-new trend latch
            just_started = (bull_active and not prev_bull_active) or (bear_active and not prev_bear_active)
            if just_started:
                trend_extreme = h if d == 1 else l
                bars_since_extreme = 0
                is_paused = False
                breakout_level = np.nan
                breakout_countdown = 0
                trend_best_up_frac = last_h1 if (d == 1 and not np.isnan(last_h1)) else np.nan
                trend_best_down_frac = last_l1 if (d == -1 and not np.isnan(last_l1)) else np.nan

            # Track best in-trend confirmed swing fractal
            if d == 1 and not np.isnan(conf_up[i]):
                trend_best_up_frac = conf_up[i] if np.isnan(trend_best_up_frac) else max(trend_best_up_frac, conf_up[i])
            if d == -1 and not np.isnan(conf_down[i]):
                trend_best_down_frac = conf_down[i] if np.isnan(trend_best_down_frac) else min(trend_best_down_frac, conf_down[i])

            # --- B. 3-STATE ANTI-SIDEWAYS & BREAKOUT ENGINE ---
            if not is_paused:
                made_new_extreme = (h > trend_extreme) if d == 1 else (l < trend_extreme)
                if made_new_extreme:
                    trend_extreme = h if d == 1 else l
                    bars_since_extreme = 0
                else:
                    bars_since_extreme += 1

                if bars_since_extreme >= STAGNATION_BARS:
                    is_paused = True
                    # Lock breakout level to the swing fractal extreme (fallback to trend_extreme if no fractal yet)
                    if d == 1:
                        breakout_level = trend_best_up_frac if not np.isnan(trend_best_up_frac) else trend_extreme
                    else:
                        breakout_level = trend_best_down_frac if not np.isnan(trend_best_down_frac) else trend_extreme
            else:
                bars_since_extreme += 1
                # Check for re-activation breakout beyond the swing fractal
                trigger_val = c if BREAKOUT_REQUIRES_CLOSE else (h if d == 1 else l)
                broke_out = (trigger_val > breakout_level) if d == 1 else (trigger_val < breakout_level)

                if broke_out:
                    is_paused = False
                    breakout_countdown = BREAKOUT_BOOST_BARS
                    trend_extreme = max(trend_extreme, h) if d == 1 else min(trend_extreme, l)
                    bars_since_extreme = 0

            out_bars_stuck[i] = bars_since_extreme
            out_bo_level[i] = breakout_level

            if is_paused:
                out_state[i] = "PAUSED"
                continue
            elif breakout_countdown > 0:
                out_state[i] = "BREAKOUT"
                bo_bonus = BREAKOUT_BONUS_PTS
                breakout_countdown -= 1
            else:
                out_state[i] = "ACTIVE"
                bo_bonus = 0.0

            # --- C. 3-FACTOR SIMPLE SCORING ---
            # 1) EMA Velocity / Slope (ATR-normalized over SLOPE_LOOKBACK_BARS)
            if i >= SLOPE_LOOKBACK_BARS:
                fast_move = ((ef[i] - ef[i - SLOPE_LOOKBACK_BARS]) * d) / atr
                slow_move = ((es[i] - es[i - SLOPE_LOOKBACK_BARS]) * d) / atr
                avg_ema_move = 0.5 * (fast_move + slow_move)
            else:
                avg_ema_move = 0.0
            slope_norm = np.clip(avg_ema_move / SLOPE_FULL_SCORE_ATR, 0.0, 1.0)
            slope_pts = slope_norm * WEIGHT_EMA_SLOPE

            # 2) Market Structure & Fractal Breakout Alignment
            struct_norm = 0.0
            if not (np.isnan(last_h1) or np.isnan(last_h2) or np.isnan(last_l1) or np.isnan(last_l2)):
                if d == 1:
                    if last_h1 > last_h2: struct_norm += 0.35  # Higher High
                    if last_l1 > last_l2: struct_norm += 0.35  # Higher Low
                    if c > last_h1:       struct_norm += 0.30  # Active BOS above latest swing high
                else:
                    if last_h1 < last_h2: struct_norm += 0.35  # Lower High
                    if last_l1 < last_l2: struct_norm += 0.35  # Lower Low
                    if c < last_l1:       struct_norm += 0.30  # Active BOS below latest swing low
            struct_pts = struct_norm * WEIGHT_STRUCTURE

            # 3) Proven Trend Duration (Plateau-capped — never penalizes long trends)
            dur_norm = min(trend_strength / float(DURATION_PLATEAU_BARS), 1.0)
            dur_pts = dur_norm * WEIGHT_DURATION

            # Combine + Bonuses (capped at SCORE_CAP)
            total_bonus = asset_bonus + bo_bonus
            total_score = min(SCORE_CAP, slope_pts + struct_pts + dur_pts + total_bonus)

            out_slope_score[i] = round(slope_pts, 1)
            out_struct_score[i] = round(struct_pts, 1)
            out_dur_score[i] = round(dur_pts, 1)
            out_bonus_pts[i] = round(total_bonus, 1)
            out_total_score[i] = round(total_score, 1)

        df["Pair"] = name
        df["Category"] = category
        df["Dir"] = out_dir
        df["Dir_Label"] = np.where(out_dir == 1, "BULLISH", np.where(out_dir == -1, "BEARISH", "NEUTRAL"))
        df["Strength"] = out_strength
        df["State"] = out_state
        df["Bars_Stuck"] = out_bars_stuck
        df["Breakout_Lvl"] = out_bo_level
        df["Slope_Pts"] = out_slope_score
        df["Struct_Pts"] = out_struct_score
        df["Dur_Pts"] = out_dur_score
        df["Bonus_Pts"] = out_bonus_pts
        df["Total_Score"] = out_total_score

        return df, h1_df
    except Exception:
        return None


def extract_fx_currencies(pair: str, category: str):
    """Returns [BASE, QUOTE] for 6-char FX pairs; empty list for commodities/crypto."""
    if category in ("FX Major", "FX Cross") and len(pair) == 6:
        return [pair[:3], pair[3:6]]
    return []


def select_top_n_with_currency_cap(day_df: pd.DataFrame, top_n: int, max_per_ccy: int):
    """
    Filters to ACTIVE/BREAKOUT pairs, sorts by Total_Score descending,
    and caps correlated FX pairs so no single currency exceeds max_per_ccy slots.
    Also caps crypto/altcoin pairs to MAX_CRYPTO_TOP_N.
    Tie-breaker: Slope_Pts desc, then Strength ASCENDING (fresher trends first when tied).
    """
    eligible = day_df[day_df["State"].isin(["ACTIVE", "BREAKOUT"])].sort_values(
        ["Total_Score", "Slope_Pts", "Strength"], ascending=[False, False, True]
    )

    selected = []
    ccy_counts = {}
    crypto_count = 0

    for _, row in eligible.iterrows():
        # Currency correlation cap
        ccys = extract_fx_currencies(row["Pair"], row["Category"])
        if any(ccy_counts.get(c, 0) >= max_per_ccy for c in ccys):
            continue
        # Crypto/Altcoin cap
        is_crypto = row["Category"] in ("Crypto", "Altcoin")
        if is_crypto and crypto_count >= MAX_CRYPTO_TOP_N:
            continue
        selected.append(row)
        for c in ccys:
            ccy_counts[c] = ccy_counts.get(c, 0) + 1
        if is_crypto:
            crypto_count += 1
        if len(selected) >= top_n:
            break

    return selected


# ==============================================================================
# 🚀  RUN SCANNER
# ==============================================================================
print(f"Scanning {len(UNIVERSE)} H4 instruments with TrendPulse + Anti-Sideways Engine...")

pair_dfs = {}
pair_h1_dfs = {}
for name, (ticker, cat) in UNIVERSE.items():
    res = analyze_pair(name, ticker, cat)
    if res is not None:
        pair_dfs[name], pair_h1_dfs[name] = res

print(f"✓ Loaded {len(pair_dfs)} pairs successfully.\n")
if not pair_dfs:
    raise RuntimeError("No data downloaded. Check internet connection or yfinance availability.")

now_ist = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=5, minutes=30)).tz_localize(None)

# Pick one snapshot bar per (Trade_Date, Pair)
# ZERO-LOOKAHEAD CARRY-OVER:
# Build candidate weekday dates where >= 15 pairs have 1H candles between 07:30 and 21:00 IST.
# For each (date, pair) that traded on that date, pick the most recent H4 bar with
# IST_Close_Dt <= YYYY-MM-DD 07:30:00 within the prior 72 hours (carries Friday cleanly into Monday).
if TARGET_IST_HOUR is not None:
    date_to_pairs = {}
    for name, h1_df in pair_h1_dfs.items():
        day_midnight = h1_df["IST_Dt"].dt.normalize()
        win_start = day_midnight + pd.Timedelta(hours=TARGET_IST_HOUR, minutes=TARGET_IST_MINUTE)
        win_end = day_midnight + pd.Timedelta(hours=BACKTEST_EXIT_IST_HOUR)
        in_win = (h1_df["IST_Dt"] >= win_start) & (h1_df["IST_Close_Dt"] <= win_end)
        for dt in h1_df.loc[in_win, "IST_Date"].unique():
            date_to_pairs.setdefault(dt, []).append(name)

    candidate_dates = sorted(dt for dt, pairs in date_to_pairs.items() if len(pairs) >= 15)
    if EXCLUDE_WEEKENDS:
        candidate_dates = [dt for dt in candidate_dates if pd.Timestamp(dt).dayofweek < 5]

    pair_close_dts = {
        name: pdf["IST_Close_Dt"].to_numpy(dtype="datetime64[ns]")
        for name, pdf in pair_dfs.items()
    }

    snap_rows = []
    for dt in candidate_dates:
        cutoff_ts = pd.Timestamp(dt) + pd.Timedelta(hours=TARGET_IST_HOUR, minutes=TARGET_IST_MINUTE)
        earliest_ts = cutoff_ts - pd.Timedelta(hours=72)
        cutoff_np = np.datetime64(cutoff_ts.strftime("%Y-%m-%dT%H:%M:%S"), "ns")
        earliest_np = np.datetime64(earliest_ts.strftime("%Y-%m-%dT%H:%M:%S"), "ns")

        for name in date_to_pairs[dt]:
            close_arr = pair_close_dts[name]
            idx = int(np.searchsorted(close_arr, cutoff_np, side="right")) - 1
            if idx >= 0 and close_arr[idx] >= earliest_np:
                row = pair_dfs[name].iloc[idx].copy()
                row["Trade_Date"] = dt
                snap_rows.append(row)

    daily_snaps = pd.DataFrame(snap_rows) if snap_rows else pd.DataFrame()
else:
    all_bars = pd.concat(pair_dfs.values(), ignore_index=True)
    daily_snaps = (
        all_bars.sort_values(["IST_Date", "Pair", "Total_Score"], ascending=[True, True, False])
        .groupby(["IST_Date", "Pair"], as_index=False)
        .first()
    )
    daily_snaps["Trade_Date"] = daily_snaps["IST_Date"]
    if EXCLUDE_WEEKENDS:
        daily_snaps["_weekday"] = pd.to_datetime(daily_snaps["Trade_Date"]).dt.dayofweek
        daily_snaps = daily_snaps[daily_snaps["_weekday"] < 5].drop(columns=["_weekday"])

if len(daily_snaps) > 0:
    date_counts = daily_snaps.groupby("Trade_Date")["Pair"].count()
    valid_dates = sorted(date_counts[date_counts >= 15].index.tolist())[-REVIEW_DAYS:]
else:
    valid_dates = []

# Build Historical Daily Top-5 Review Table
daily_rankings_json = {}
csv_rows = []

for dt in valid_dates:
    day_df = daily_snaps[daily_snaps["Trade_Date"] == dt]
    top_rows = select_top_n_with_currency_cap(day_df, TOP_N_PER_DAY, MAX_SAME_CURRENCY_TOP_N)
    paused_list = day_df[day_df["State"] == "PAUSED"]["Pair"].tolist()

    day_items = []
    for rank, r in enumerate(top_rows, start=1):
        item = {
            "rank": rank,
            "pair": str(r["Pair"]),
            "category": str(r["Category"]),
            "dir": str(r["Dir_Label"]),
            "state": str(r["State"]),
            "strength": int(r["Strength"]),
            "bars_stuck": int(r["Bars_Stuck"]),
            "score": float(r["Total_Score"]),
            "slope": float(r["Slope_Pts"]),
            "struct": float(r["Struct_Pts"]),
            "dur": float(r["Dur_Pts"]),
            "bonus": float(r["Bonus_Pts"]),
            "ist_bar": r["IST_Dt"].strftime("%Y-%m-%d %H:%M IST"),
            "ist_unix": int(r["ist_unix"]),
            "paused_count": len(paused_list),
        }
        day_items.append(item)
        csv_rows.append({
            "Date": dt,
            "Rank": rank,
            "Pair": item["pair"],
            "Category": item["category"],
            "Direction": item["dir"],
            "State": item["state"],
            "Total_Score": item["score"],
            "Slope_Pts": item["slope"],
            "Struct_Pts": item["struct"],
            "Dur_Pts": item["dur"],
            "Bonus_Pts": item["bonus"],
            "TP_Strength": item["strength"],
            "Bars_Stuck": item["bars_stuck"],
            "Snapshot_IST": item["ist_bar"],
            "My_Manual_Pick": "",  # <-- Mark YES / NO here during manual review
        })

    daily_rankings_json[dt] = day_items

# Build LIVE NOW Snapshot (CLOSED H4 BARS ONLY)
live_rows = []
for d in pair_dfs.values():
    if len(d) >= 2 and d.iloc[-1]["IST_Close_Dt"] > now_ist:
        live_rows.append(d.iloc[-2])
    else:
        live_rows.append(d.iloc[-1])
live_latest = pd.DataFrame(live_rows)
live_top = select_top_n_with_currency_cap(live_latest, TOP_N_PER_DAY, MAX_SAME_CURRENCY_TOP_N)
live_paused = live_latest[live_latest["State"] == "PAUSED"].sort_values("Strength", ascending=False)

live_items = []
for rank, r in enumerate(live_top, start=1):
    live_items.append({
        "rank": rank,
        "pair": str(r["Pair"]),
        "category": str(r["Category"]),
        "dir": str(r["Dir_Label"]),
        "state": str(r["State"]),
        "strength": int(r["Strength"]),
        "bars_stuck": int(r["Bars_Stuck"]),
        "score": float(r["Total_Score"]),
        "slope": float(r["Slope_Pts"]),
        "struct": float(r["Struct_Pts"]),
        "dur": float(r["Dur_Pts"]),
        "bonus": float(r["Bonus_Pts"]),
        "ist_bar": r["IST_Dt"].strftime("%Y-%m-%d %H:%M IST"),
        "ist_unix": int(r["ist_unix"]),
        "paused_count": len(live_paused),
    })
daily_rankings_json["LIVE"] = live_items

# ==============================================================================
# 📊  HISTORICAL WIN-RATE BACKTEST (1H bars: 07:30–21:00 IST, pure win, no SL)
# ==============================================================================
backtest_rows = []
for dt in valid_dates:
    day_items = daily_rankings_json.get(dt, [])
    for item in day_items:
        pair_name = item["pair"]
        h4_dir = 1 if item["dir"] == "BULLISH" else -1
        snapshot_unix = item["ist_unix"]

        if pair_name not in pair_dfs or pair_name not in pair_h1_dfs:
            continue

        pdf = pair_dfs[pair_name]
        h1 = pair_h1_dfs[pair_name]

        # Find the scored H4 snapshot bar for ATR
        snap_mask = pdf["ist_unix"] == snapshot_unix
        if not snap_mask.any():
            continue
        snap_idx = pdf.index[snap_mask][0]
        snap_atr = float(pdf.loc[snap_idx, "ATR"])
        target_move = snap_atr * WIN_ATR_MULTIPLE

        # Evaluate outcomes on 1H bars inside [07:30, 21:00] IST
        if TARGET_IST_HOUR is not None:
            window_start = pd.Timestamp(dt) + pd.Timedelta(hours=TARGET_IST_HOUR, minutes=TARGET_IST_MINUTE)
        else:
            window_start = pdf.loc[snap_idx, "IST_Close_Dt"]
        window_end = pd.Timestamp(dt) + pd.Timedelta(hours=BACKTEST_EXIT_IST_HOUR)

        if window_end > now_ist:
            continue  # Skip unfinished current day

        remaining = h1[(h1["IST_Dt"] >= window_start) & (h1["IST_Close_Dt"] <= window_end)]
        if len(remaining) == 0:
            continue

        # Entry price: Open of the first 1H bar at or after 07:30 IST
        snap_entry = float(remaining.iloc[0]["Open"])

        # Pure win condition (NO stop loss) + informational MAE_ATR
        if h4_dir == 1:  # Bullish
            best_price = float(remaining["High"].max())
            worst_price = float(remaining["Low"].min())
            max_favorable = best_price - snap_entry
            max_adverse = max(0.0, snap_entry - worst_price)
        else:  # Bearish
            best_price = float(remaining["Low"].min())
            worst_price = float(remaining["High"].max())
            max_favorable = snap_entry - best_price
            max_adverse = max(0.0, worst_price - snap_entry)

        won = max_favorable >= target_move
        atr_multiple_achieved = max_favorable / snap_atr if snap_atr > 0 else 0.0
        mae_atr = max_adverse / snap_atr if snap_atr > 0 else 0.0

        bt_result = "\u2705 WIN" if won else "\u274c LOSS"
        backtest_rows.append({
            "Date": dt,
            "Rank": item["rank"],
            "Pair": pair_name,
            "Direction": item["dir"],
            "Score": item["score"],
            "ATR": round(snap_atr, 5),
            "Target_Move": round(target_move, 5),
            "Max_Favorable": round(max_favorable, 5),
            "ATR_Multiple": round(atr_multiple_achieved, 2),
            "MAE_ATR": round(mae_atr, 2),
            "Result": bt_result,
        })

# Build backtest lookup for HTML: (date, pair) -> result
bt_lookup = {}
if backtest_rows:
    for row in backtest_rows:
        bt_lookup[(row["Date"], row["Pair"])] = row["Result"]

# Inject backtest results into daily_rankings_json for HTML viewer
for dt in valid_dates:
    for item in daily_rankings_json.get(dt, []):
        item["result"] = bt_lookup.get((dt, item["pair"]), "")

# ==============================================================================
# 📊  TERMINAL OUTPUT
# ==============================================================================

# --- USER-FRIENDLY OVERVIEW BOX ---
print()
if live_items:
    top = live_items[0]
    dir_word = "going DOWN (Bearish)" if top["dir"] == "BEARISH" else "going UP (Bullish)"
    atr_val = ""
    top_live_match = live_latest[live_latest["Pair"] == top["pair"]]
    if len(top_live_match) > 0:
        atr_val = f" (\u2248 {top_live_match.iloc[0]['ATR']:.4f})"

    # Count stats
    n_active = sum(1 for it in live_items if it["state"] == "ACTIVE")
    n_breakout = sum(1 for it in live_items if it["state"] == "BREAKOUT")
    n_paused = len(live_paused)
    total_trending = len(live_latest[live_latest["State"].isin(["ACTIVE", "BREAKOUT"])])
    total_neutral = len(live_latest[live_latest["State"] == "NEUTRAL"])

    runners = ""
    if len(live_items) > 1:
        runner_parts = [f"#{it['rank']} {it['pair']} {it['dir']} ({it['score']})" for it in live_items[1:4]]
        runners = " | ".join(runner_parts)

    box_width = 72
    print("\u2554" + "\u2550" * box_width + "\u2557")
    print("\u2551" + f"  \U0001f3af TODAY'S TOP PICK: {top['pair']} \u2014 {top['dir']}".ljust(box_width) + "\u2551")
    print("\u2551" + f"  Score: {top['score']} | State: {top['state']} | Strength: {top['strength']} bars".ljust(box_width) + "\u2551")
    print("\u2551" + "".ljust(box_width) + "\u2551")
    print("\u2551" + f"  The pair is {dir_word} on H4 with momentum.".ljust(box_width) + "\u2551")
    print("\u2551" + f"  Win condition: needs {WIN_ATR_MULTIPLE}x H4 ATR move{atr_val} in trend dir today.".ljust(box_width) + "\u2551")
    print("\u2551" + "".ljust(box_width) + "\u2551")
    if runners:
        print("\u2551" + f"  RUNNERS UP: {runners}".ljust(box_width) + "\u2551")
        print("\u2551" + "".ljust(box_width) + "\u2551")
    print("\u2551" + f"  \U0001f4c8 Market: {total_trending} trending | {n_paused} paused | {total_neutral} neutral".ljust(box_width) + "\u2551")
    print("\u255a" + "\u2550" * box_width + "\u255d")
else:
    print("\u2554" + "\u2550" * 72 + "\u2557")
    print("\u2551" + "  \u26a0\ufe0f  No ACTIVE or BREAKOUT pairs right now.".ljust(72) + "\u2551")
    print("\u255a" + "\u2550" * 72 + "\u255d")

# --- DETAILED TECHNICAL TABLE ---
print()
print("=" * 120)
print(f"\U0001f3c6 LIVE NOW \u2014 TOP {TOP_N_PER_DAY} TRENDPULSE H4 PAIRS (Currency Cap: Max {MAX_SAME_CURRENCY_TOP_N} per FX ccy | Crypto Cap: Max {MAX_CRYPTO_TOP_N})")
print("=" * 120)
if live_items:
    live_print_df = pd.DataFrame(live_items)[
        ["rank", "pair", "category", "dir", "state", "score", "slope", "struct", "dur", "bonus", "strength", "ist_bar"]
    ]
    # Rename for display
    live_print_df.columns = ["#", "Pair", "Category", "H4 Dir", "State", "Score", "Slope", "Struct", "Dur", "Bonus", "Str", "Snapshot IST"]
    print(live_print_df.to_string(index=False))
else:
    print("No ACTIVE or BREAKOUT TrendPulse pairs right now.")

print(f"\n\u23f8\ufe0f  CURRENTLY PAUSED / SIDEWAYS (Filtered out \u2014 waiting for 4H close beyond swing fractal):")
if len(live_paused) > 0:
    paused_cols = ["Pair", "Category", "Dir_Label", "Strength", "Bars_Stuck", "Breakout_Lvl"]
    print(live_paused[paused_cols].to_string(index=False))
else:
    print("None.")

# ==============================================================================
# 📊  BACKTEST RESULTS DISPLAY
# ==============================================================================
entry_str = f"{TARGET_IST_HOUR:02d}:{TARGET_IST_MINUTE:02d}" if TARGET_IST_HOUR is not None else "Best Bar"
exit_str = f"{BACKTEST_EXIT_IST_HOUR:02d}:00"
print()
print("=" * 120)
print(f"\U0001f4ca HISTORICAL BACKTEST \u2014 Win: {WIN_ATR_MULTIPLE}x H4 ATR | Entry: {entry_str} IST (1H Open) | Window: {entry_str}\u2013{exit_str} IST (1H bars)")
print("=" * 120)

if backtest_rows:
    bt_df = pd.DataFrame(backtest_rows)

    # Print full backtest table
    sep_line = "\u2014" * 120
    print(f"\n{sep_line}")
    print(f" FULL BACKTEST DATA ({len(bt_df)} picks across {bt_df['Date'].nunique()} days)")
    print(f"{sep_line}")
    print(bt_df.to_string(index=False))

    # Summary stats
    total_picks = len(bt_df)
    total_wins = len(bt_df[bt_df["Result"] == "\u2705 WIN"])
    overall_wr = (total_wins / total_picks * 100) if total_picks > 0 else 0
    avg_atr_mult = bt_df["ATR_Multiple"].mean()
    max_atr_mult = bt_df["ATR_Multiple"].max()
    median_atr_mult = bt_df["ATR_Multiple"].median()
    avg_mae_atr = bt_df["MAE_ATR"].mean()
    median_mae_atr = bt_df["MAE_ATR"].median()
    max_mae_atr = bt_df["MAE_ATR"].max()

    sep_short = "\u2014" * 80
    print(f"\n{sep_short}")
    print(f" OVERALL SUMMARY")
    print(f"{sep_short}")
    print(f"  Overall Win Rate:     {total_wins}/{total_picks} = {overall_wr:.1f}%")
    print(f"  Avg ATR Multiple:     {avg_atr_mult:.2f}x")
    print(f"  Median ATR Multiple:  {median_atr_mult:.2f}x")
    print(f"  Best ATR Multiple:    {max_atr_mult:.2f}x")
    print(f"  Avg MAE (Adverse):    {avg_mae_atr:.2f}x ATR")
    print(f"  Median MAE (Adverse): {median_mae_atr:.2f}x ATR")
    print(f"  Worst MAE (Adverse):  {max_mae_atr:.2f}x ATR")

    # "Any 1 of Top 5 won" per-day stat
    bt_df["_won"] = bt_df["Result"] == "\u2705 WIN"
    day_any_win = bt_df.groupby("Date")["_won"].any()
    days_with_any_win = day_any_win.sum()
    days_total = len(day_any_win)
    any_win_pct = (days_with_any_win / days_total * 100) if days_total > 0 else 0
    print(f"\n  Any 1 of Top {TOP_N_PER_DAY} Won:   {days_with_any_win}/{days_total} days = {any_win_pct:.1f}%")

    # Win/Loss streaks
    results_list = bt_df["Result"].tolist()
    max_win_streak = max_loss_streak = cur_win = cur_loss = 0
    for r in results_list:
        if r == "\u2705 WIN":
            cur_win += 1
            cur_loss = 0
        else:
            cur_loss += 1
            cur_win = 0
        max_win_streak = max(max_win_streak, cur_win)
        max_loss_streak = max(max_loss_streak, cur_loss)
    print(f"  Best Win Streak:      {max_win_streak}")
    print(f"  Worst Loss Streak:    {max_loss_streak}")

    # Per-rank breakdown
    print(f"\n  Per-Rank Win Rates:")
    for rank in sorted(bt_df["Rank"].unique()):
        rank_df = bt_df[bt_df["Rank"] == rank]
        rank_wins = len(rank_df[rank_df["Result"] == "\u2705 WIN"])
        rank_total = len(rank_df)
        rank_wr = (rank_wins / rank_total * 100) if rank_total > 0 else 0
        rank_avg = rank_df["ATR_Multiple"].mean()
        rank_mae = rank_df["MAE_ATR"].mean()
        print(f"    #{rank}: {rank_wins}/{rank_total} = {rank_wr:.1f}%  (avg {rank_avg:.2f}x ATR | avg MAE {rank_mae:.2f}x ATR)")

    # Monthly win rate breakdown (TOP 1 ONLY)
    bt_df["Month"] = pd.to_datetime(bt_df["Date"]).dt.strftime("%Y-%m")
    top1_df = bt_df[bt_df["Rank"] == 1]
    months = sorted(top1_df["Month"].unique())
    if len(months) > 0:
        print(f"\n  Monthly Win Rates (Top #1 Pick Only):")
        for month in months:
            m_df = top1_df[top1_df["Month"] == month]
            m_wins = len(m_df[m_df["Result"] == "\u2705 WIN"])
            m_total = len(m_df)
            m_wr = (m_wins / m_total * 100) if m_total > 0 else 0
            m_avg = m_df["ATR_Multiple"].mean()
            bar = "\u2588" * int(m_wr / 5) + "\u2591" * (20 - int(m_wr / 5))
            print(f"    {month}: {m_wins}/{m_total} = {m_wr:5.1f}%  {bar}  (avg {m_avg:.2f}x ATR)")

    # Per-pair breakdown (only pairs that appeared 2+ times)
    pair_counts = bt_df["Pair"].value_counts()
    repeat_pairs = pair_counts[pair_counts >= 2].index.tolist()
    if repeat_pairs:
        print(f"\n  Per-Pair Win Rates (2+ appearances):")
        for pair in repeat_pairs:
            p_df = bt_df[bt_df["Pair"] == pair]
            p_wins = len(p_df[p_df["Result"] == "\u2705 WIN"])
            p_total = len(p_df)
            p_wr = (p_wins / p_total * 100) if p_total > 0 else 0
            p_avg = p_df["ATR_Multiple"].mean()
            print(f"    {pair:12s}: {p_wins}/{p_total} = {p_wr:5.1f}%  (avg {p_avg:.2f}x ATR)")

    # Category breakdown
    print(f"\n  Per-Category Win Rates:")
    bt_df["Category"] = bt_df["Pair"].map(lambda p: UNIVERSE.get(p, ("", "Unknown"))[1])
    for cat in sorted(bt_df["Category"].unique()):
        c_df = bt_df[bt_df["Category"] == cat]
        c_wins = len(c_df[c_df["Result"] == "\u2705 WIN"])
        c_total = len(c_df)
        c_wr = (c_wins / c_total * 100) if c_total > 0 else 0
        print(f"    {cat:14s}: {c_wins}/{c_total} = {c_wr:5.1f}%")

    # Direction breakdown
    print(f"\n  By Direction:")
    for direction in ["BULLISH", "BEARISH"]:
        d_df = bt_df[bt_df["Direction"] == direction]
        if len(d_df) > 0:
            d_wins = len(d_df[d_df["Result"] == "\u2705 WIN"])
            d_total = len(d_df)
            d_wr = (d_wins / d_total * 100) if d_total > 0 else 0
            print(f"    {direction:8s}: {d_wins}/{d_total} = {d_wr:5.1f}%")

    print(f"{sep_short}")
else:
    print("No historical backtest data available.")

# Save CSV for manual review
review_df = pd.DataFrame(csv_rows)
review_df.to_csv("trendpulse_review_sheet.csv", index=False)
print(f"\n\u2713 Saved {len(review_df)} rows ({len(valid_dates)} days) to 'trendpulse_review_sheet.csv'")

# ==============================================================================
# 🖥️  INTERACTIVE TRADINGVIEW HTML VIEWER (FAST MANUAL REVIEW)
# ==============================================================================
needed_pairs = sorted({
    item["pair"]
    for items in daily_rankings_json.values()
    for item in items
})

min_dt = valid_dates[0] if valid_dates else "2020-01-01"
cutoff_dt = pd.Timestamp(min_dt) - pd.Timedelta(days=20)
charts_payload = {}

for name in needed_pairs:
    d = pair_dfs[name]
    d = d[d["IST_Dt"] >= cutoff_dt].copy().reset_index(drop=True)
    bars_compact = []
    pivots_compact = []
    for i in range(len(d)):
        t = int(d.loc[i, "ist_unix"])
        bars_compact.append([
            t,
            round(float(d.loc[i, "Open"]), 5),
            round(float(d.loc[i, "High"]), 5),
            round(float(d.loc[i, "Low"]), 5),
            round(float(d.loc[i, "Close"]), 5),
            round(float(d.loc[i, "EMA_Fast"]), 5),
            round(float(d.loc[i, "EMA_Slow"]), 5),
            int(d.loc[i, "Dir"]),
            str(d.loc[i, "State"]),
        ])
        if bool(d.loc[i, "Plot_Up_Fractal"]):
            pivots_compact.append([t, 1])
        if bool(d.loc[i, "Plot_Down_Fractal"]):
            pivots_compact.append([t, -1])

    # Compact H1 bars ([ist_unix, O, H, L, C], trimmed to the same cutoff_dt as H4)
    h1_compact = []
    if name in pair_h1_dfs:
        h1 = pair_h1_dfs[name]
        h1 = h1[h1["IST_Dt"] >= cutoff_dt].drop_duplicates(subset=["IST_Dt"], keep="first").sort_values("IST_Dt")
        h1_unix = ((h1["IST_Dt"] - pd.Timestamp("1970-01-01")) // pd.Timedelta("1s")).astype(int)
        h1_compact = [
            [
                int(t),
                round(float(o), 5),
                round(float(hi), 5),
                round(float(lo), 5),
                round(float(c), 5),
            ]
            for t, o, hi, lo, c in zip(h1_unix, h1["Open"], h1["High"], h1["Low"], h1["Close"])
        ]

    charts_payload[name] = {"bars": bars_compact, "pivots": pivots_compact, "h1": h1_compact}

html_content = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<title>TrendPulse H4 Scanner & Manual Reviewer</title>
<script src="https://unpkg.com/lightweight-charts@4.1.0/dist/lightweight-charts.standalone.production.js"></script>
<style>
  body {{ margin:0; background:#0b0e14; color:#d1d4dc; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; overflow:hidden; }}
  #topbar {{ height:54px; background:#131722; border-bottom:1px solid #2a2e39; display:flex; align-items:center; padding:0 14px; gap:8px; overflow-x:auto; white-space:nowrap; }}
  #subbar {{ height:42px; background:#161b26; border-bottom:1px solid #2a2e39; display:flex; align-items:center; padding:0 14px; gap:12px; font-size:13px; overflow-x:auto; white-space:nowrap; }}
  .btn {{ background:#1e222d; color:#d1d4dc; border:1px solid #2a2e39; padding:6px 10px; border-radius:4px; cursor:pointer; font-weight:600; font-size:12px; flex-shrink:0; }}
  .btn:hover {{ background:#2a2e39; }}
  .btn.active {{ background:#2962FF; color:#fff; border-color:#2962FF; }}
  .btn.live.active {{ background:#00C853; color:#000; border-color:#00C853; }}
  .btn.measure-active {{ background:#2962FF; color:#fff; border-color:#5b8cff; box-shadow:0 0 0 1px rgba(41,98,255,0.45); }}
  .tf-group {{ display:inline-flex; border:1px solid #2a2e39; border-radius:4px; overflow:hidden; flex-shrink:0; }}
  .tf-group .btn {{ border:none; border-radius:0; padding:6px 10px; }}
  .tf-group .btn + .btn {{ border-left:1px solid #2a2e39; }}
  .sep {{ color:#363c4e; font-size:14px; user-select:none; }}
  select {{ background:#1e222d; color:#fff; border:1px solid #363c4e; padding:5px 8px; border-radius:4px; font-size:12px; font-weight:bold; }}
  .badge {{ padding:3px 8px; border-radius:4px; font-weight:bold; font-size:12px; display:inline-block; }}
  .b-active {{ background:rgba(0,230,118,0.18); color:#00E676; border:1px solid #00E676; }}
  .b-breakout {{ background:rgba(255,215,0,0.2); color:#FFD700; border:1px solid #FFD700; }}
  .b-win {{ background:rgba(0,230,118,0.18); color:#00E676; border:1px solid #00E676; margin-left:4px; }}
  .b-loss {{ background:rgba(244,67,54,0.18); color:#F44336; border:1px solid #F44336; margin-left:4px; }}
  #chartWrap {{ position:relative; width:100vw; height:calc(100vh - 96px); overflow:hidden; user-select:none; -webkit-user-select:none; }}
  #chartWrap.measure-cursor {{ cursor:crosshair; }}
  #chart {{ width:100%; height:100%; }}
  #ohlcLegend {{
    position:absolute; top:10px; left:12px; z-index:12; pointer-events:none;
    background:rgba(19, 23, 34, 0.80); border:1px solid rgba(54, 60, 78, 0.7);
    border-radius:5px; padding:5px 10px; font-size:12px; line-height:1.4;
    color:#d1d4dc; font-variant-numeric:tabular-nums; backdrop-filter:blur(3px);
    display:flex; flex-wrap:wrap; align-items:center; gap:10px;
  }}
  .leg-sym {{ font-weight:700; color:#fff; }}
  .leg-tf {{ background:#2a2e39; color:#9db2ff; padding:1px 5px; border-radius:3px; font-weight:700; font-size:11px; }}
  .leg-time {{ color:#8a919e; font-size:11px; }}
  .leg-k {{ color:#8a919e; margin-right:2px; }}
  .leg-up {{ color:#26a69a; font-weight:600; }}
  .leg-dn {{ color:#ef5350; font-weight:600; }}
  .leg-ema10 {{ color:#FF9800; font-weight:600; }}
  .leg-ema20 {{ color:#F44336; font-weight:600; }}
  #measureOverlay {{
    position:absolute; top:0; left:0; overflow:hidden; pointer-events:none; z-index:15;
  }}
  #measureBox {{
    position:absolute; display:none; box-sizing:border-box;
  }}
  #measureBox.up {{
    background:rgba(41, 98, 255, 0.20);
    border:1.5px solid rgba(41, 98, 255, 0.90);
  }}
  #measureBox.dn {{
    background:rgba(242, 54, 69, 0.20);
    border:1.5px solid rgba(242, 54, 69, 0.90);
  }}
  #measureAxisH {{
    position:absolute; left:0; right:0; top:50%; height:0;
    border-top:1px dashed rgba(255,255,255,0.45);
  }}
  #measureAxisV {{
    position:absolute; top:0; bottom:0; left:50%; width:0;
    border-left:1px dashed rgba(255,255,255,0.45);
  }}
  #measureInfo {{
    position:absolute; display:none; padding:6px 10px; border-radius:5px;
    font-size:12px; font-weight:600; color:#fff; white-space:nowrap;
    text-align:center; line-height:1.4; font-variant-numeric:tabular-nums;
    box-shadow:0 4px 14px rgba(0,0,0,0.48);
  }}
  #measureInfo.up {{ background:#2962FF; }}
  #measureInfo.dn {{ background:#F23645; }}
</style>
</head>
<body>
<div id="topbar">
  <strong style="color:#fff;">\U0001f4c5 DATE:</strong>
  <button class="btn" id="prevBtn">\u25c0 Prev</button>
  <select id="dateSelect"></select>
  <button class="btn" id="nextBtn">Next \u25b6</button>
  <button class="btn live" id="liveBtn">\U0001f534 LIVE NOW</button>
  <span class="sep">|</span>
  <div class="tf-group">
    <button class="btn active" id="tfH4Btn">H4</button>
    <button class="btn" id="tfH1Btn">H1</button>
  </div>
  <button class="btn" id="measureBtn" title="Measure Ruler Tool (Shift + Click to start, Esc to clear)">\U0001f4cf Measure</button>
  <span style="color:#8a919e;font-size:12px;margin-left:2px;">| TOP {TOP_N_PER_DAY}:</span>
  <div id="tabs" style="display:flex;gap:6px;"></div>
</div>
<div id="subbar">
  <div id="stateBadge" class="badge b-active"></div>
  <div id="resultsBadges" style="display:inline-flex;gap:2px;"></div>
  <div id="meta" style="color:#e0e3eb;font-weight:600;"></div>
</div>
<div id="chartWrap">
  <div id="chart"></div>
  <div id="ohlcLegend"></div>
  <div id="measureOverlay">
    <div id="measureBox">
      <div id="measureAxisH"></div>
      <div id="measureAxisV"></div>
    </div>
    <div id="measureInfo"></div>
  </div>
</div>
<script>
  const chartData = {json.dumps(charts_payload)};
  const dailyRankings = {json.dumps(daily_rankings_json)};
  const validDates = {json.dumps(valid_dates)};
  const TARGET_IST_HOUR = {json.dumps(TARGET_IST_HOUR)};
  const TARGET_IST_MINUTE = {json.dumps(TARGET_IST_MINUTE)};
  const BACKTEST_EXIT_IST_HOUR = {json.dumps(BACKTEST_EXIT_IST_HOUR)};

  let currentMode = "LIVE";
  let currentIdx = 0;
  let currentTf = "H4";

  // Active series lookup for live OHLC legend
  let activePairName = "";
  let activeBarMap = new Map();
  let activeDefaultBar = null;

  // Measure (Ruler) tool state
  let measureToolArmed = false;
  let measureState = "idle"; // "idle" | "drawing" | "locked"
  let measureP1 = null;      // {{ logical, price }}
  let measureP2 = null;      // {{ logical, price }}
  let measureDownPos = null;
  let measureRafId = null;
  let lastMeasureGeom = "";

  const chartWrap = document.getElementById('chartWrap');
  const chartEl = document.getElementById('chart');
  const ohlcLegend = document.getElementById('ohlcLegend');
  const measureOverlay = document.getElementById('measureOverlay');
  const measureBox = document.getElementById('measureBox');
  const measureInfo = document.getElementById('measureInfo');
  const tfH4Btn = document.getElementById('tfH4Btn');
  const tfH1Btn = document.getElementById('tfH1Btn');
  const measureBtn = document.getElementById('measureBtn');

  const chart = LightweightCharts.createChart(chartEl, {{
    width: chartWrap.clientWidth,
    height: chartWrap.clientHeight,
    layout: {{ background: {{ color: '#0b0e14' }}, textColor: '#d1d4dc' }},
    grid: {{ vertLines: {{ color: '#161a25' }}, horzLines: {{ color: '#161a25' }} }},
    crosshair: {{
      mode: LightweightCharts.CrosshairMode.Normal,
      vertLine: {{
        visible: true,
        style: LightweightCharts.LineStyle.Dashed,
        width: 1,
        color: '#758696',
        labelVisible: true,
        labelBackgroundColor: '#2962FF'
      }},
      horzLine: {{
        visible: true,
        style: LightweightCharts.LineStyle.Dashed,
        width: 1,
        color: '#758696',
        labelVisible: true,
        labelBackgroundColor: '#2962FF'
      }}
    }},
    timeScale: {{ timeVisible: true, secondsVisible: false }}
  }});

  const candleSeries = chart.addCandlestickSeries({{
    upColor: '#FFFFFF', downColor: '#4285F4', borderVisible: false,
    wickUpColor: '#FFFFFF', wickDownColor: '#4285F4'
  }});
  const fastEma = chart.addLineSeries({{ color: '#FF9800', lineWidth: 2, priceLineVisible: false, lastValueVisible: false }});
  const slowEma = chart.addLineSeries({{ color: '#F44336', lineWidth: 2, priceLineVisible: false, lastValueVisible: false }});

  const dateSelect = document.getElementById('dateSelect');
  const liveOpt = document.createElement('option');
  liveOpt.value = "LIVE"; liveOpt.innerText = "\U0001f534 LIVE NOW";
  dateSelect.appendChild(liveOpt);
  [...validDates].reverse().forEach(dt => {{
    const list = dailyRankings[dt] || [];
    const top1 = list.length ? `#1 ${{list[0].pair}} (${{list[0].score}})` : "No Active Pairs";
    const opt = document.createElement('option');
    opt.value = dt; opt.innerText = `${{dt}} \u2014 ${{top1}}`;
    dateSelect.appendChild(opt);
  }});

  // ---------- Helpers ----------
  function formatPrice(val) {{
    if (val === null || val === undefined || isNaN(val)) return '-';
    const abs = Math.abs(val);
    if (abs >= 1000) return val.toFixed(2);
    if (abs >= 10) return val.toFixed(3);
    return val.toFixed(5);
  }}

  function formatSignedPrice(diff, refPrice) {{
    const absRef = Math.abs(refPrice || diff || 1);
    const decimals = absRef >= 1000 ? 2 : (absRef >= 10 ? 3 : 5);
    const sign = diff >= 0 ? '+' : '';
    return `${{sign}}${{diff.toFixed(decimals)}}`;
  }}

  function formatIstUnix(unixSec) {{
    const d = new Date(unixSec * 1000);
    const yyyy = d.getUTCFullYear();
    const mm = String(d.getUTCMonth() + 1).padStart(2, '0');
    const dd = String(d.getUTCDate()).padStart(2, '0');
    const hh = String(d.getUTCHours()).padStart(2, '0');
    const mi = String(d.getUTCMinutes()).padStart(2, '0');
    return `${{yyyy}}-${{mm}}-${{dd}} ${{hh}}:${{mi}} IST`;
  }}

  function formatDuration(bars, tf) {{
    const totalHours = bars * (tf === "H1" ? 1 : 4);
    if (totalHours < 48) return `${{totalHours}}h`;
    const days = Math.floor(totalHours / 24);
    const remH = totalHours % 24;
    return remH > 0 ? `${{days}}d ${{remH}}h` : `${{days}}d`;
  }}

  function getPlotBounds() {{
    const totalW = chartWrap.clientWidth;
    const totalH = chartWrap.clientHeight;
    let rightAxisW = 65;
    let timeAxisH = 28;
    try {{
      if (chart.priceScale && chart.priceScale('right') && typeof chart.priceScale('right').width === 'function') {{
        rightAxisW = chart.priceScale('right').width();
      }}
      if (chart.timeScale && typeof chart.timeScale().height === 'function') {{
        timeAxisH = chart.timeScale().height();
      }}
    }} catch (_) {{}}
    return {{
      plotW: Math.max(0, totalW - rightAxisW),
      plotH: Math.max(0, totalH - timeAxisH)
    }};
  }}

  function syncOverlayBounds() {{
    const {{ plotW, plotH }} = getPlotBounds();
    measureOverlay.style.width = `${{plotW}}px`;
    measureOverlay.style.height = `${{plotH}}px`;
  }}

  // ---------- OHLC Floating Legend ----------
  function renderOhlcLegend(bar) {{
    if (!bar || !activePairName) {{
      ohlcLegend.innerHTML = '';
      return;
    }}
    const chg = bar.close - bar.open;
    const pct = bar.open !== 0 ? (chg / bar.open) * 100 : 0;
    const cls = chg >= 0 ? 'leg-up' : 'leg-dn';
    const sign = chg >= 0 ? '+' : '';
    const emaHtml = (currentTf === "H4" && bar.ef !== undefined && bar.es !== undefined)
      ? `<span><span class="leg-k">EMA10</span><span class="leg-ema10">${{formatPrice(bar.ef)}}</span></span>` +
        `<span><span class="leg-k">EMA20</span><span class="leg-ema20">${{formatPrice(bar.es)}}</span></span>`
      : '';

    ohlcLegend.innerHTML =
      `<span class="leg-sym">${{activePairName}}</span>` +
      `<span class="leg-tf">${{currentTf}}</span>` +
      `<span class="leg-time">${{formatIstUnix(bar.time)}}</span>` +
      `<span><span class="leg-k">O</span><span class="${{cls}}">${{formatPrice(bar.open)}}</span></span>` +
      `<span><span class="leg-k">H</span><span class="${{cls}}">${{formatPrice(bar.high)}}</span></span>` +
      `<span><span class="leg-k">L</span><span class="${{cls}}">${{formatPrice(bar.low)}}</span></span>` +
      `<span><span class="leg-k">C</span><span class="${{cls}}">${{formatPrice(bar.close)}}</span></span>` +
      `<span class="${{cls}}">${{formatSignedPrice(chg, bar.open)}} (${{sign}}${{pct.toFixed(2)}}%)</span>` +
      emaHtml;
  }}

  chart.subscribeCrosshairMove(param => {{
    if (!param || !param.point || param.time === undefined || param.point.x < 0 || param.point.y < 0) {{
      renderOhlcLegend(activeDefaultBar);
      return;
    }}
    const cached = activeBarMap.get(param.time);
    if (cached) {{
      renderOhlcLegend(cached);
      return;
    }}
    const data = param.seriesData ? param.seriesData.get(candleSeries) : null;
    if (data && data.open !== undefined) {{
      renderOhlcLegend({{
        time: param.time,
        open: data.open,
        high: data.high,
        low: data.low,
        close: data.close
      }});
    }} else {{
      renderOhlcLegend(activeDefaultBar);
    }}
  }});

  // ---------- TradingView-Style Measure (Ruler) Tool ----------
  function updateMeasureBtnUI() {{
    measureBtn.classList.toggle('measure-active', measureToolArmed);
    chartWrap.classList.toggle('measure-cursor', measureToolArmed || measureState === 'drawing');
  }}

  function stopMeasureSyncLoop() {{
    if (measureRafId !== null) {{
      cancelAnimationFrame(measureRafId);
      measureRafId = null;
    }}
  }}

  function startMeasureSyncLoop() {{
    if (measureRafId !== null) return;
    const tick = () => {{
      if (measureState === 'idle') {{
        measureRafId = null;
        return;
      }}
      renderMeasureOverlay(false);
      measureRafId = requestAnimationFrame(tick);
    }};
    measureRafId = requestAnimationFrame(tick);
  }}

  function hideMeasureOverlay() {{
    measureBox.style.display = 'none';
    measureInfo.style.display = 'none';
    lastMeasureGeom = "";
    stopMeasureSyncLoop();
  }}

  function clearMeasure(disarmTool) {{
    measureState = 'idle';
    measureP1 = null;
    measureP2 = null;
    measureDownPos = null;
    if (disarmTool) measureToolArmed = false;
    updateMeasureBtnUI();
    hideMeasureOverlay();
  }}

  function renderMeasureOverlay(force) {{
    if (measureState === 'idle' || !measureP1 || !measureP2) {{
      hideMeasureOverlay();
      return;
    }}

    const {{ plotW, plotH }} = getPlotBounds();
    syncOverlayBounds();

    const x1 = chart.timeScale().logicalToCoordinate(measureP1.logical);
    const x2 = chart.timeScale().logicalToCoordinate(measureP2.logical);
    const y1 = candleSeries.priceToCoordinate(measureP1.price);
    const y2 = candleSeries.priceToCoordinate(measureP2.price);

    if (x1 === null || x2 === null || y1 === null || y2 === null ||
        isNaN(x1) || isNaN(x2) || isNaN(y1) || isNaN(y2)) {{
      measureBox.style.display = 'none';
      measureInfo.style.display = 'none';
      lastMeasureGeom = "";
      return;
    }}

    const geomKey = `${{x1.toFixed(1)}}|${{y1.toFixed(1)}}|${{x2.toFixed(1)}}|${{y2.toFixed(1)}}|${{plotW}}|${{plotH}}|${{currentTf}}`;
    if (!force && geomKey === lastMeasureGeom) return;
    lastMeasureGeom = geomKey;

    const left = Math.min(x1, x2);
    const right = Math.max(x1, x2);
    const top = Math.min(y1, y2);
    const bottom = Math.max(y1, y2);
    const width = Math.max(1, right - left);
    const height = Math.max(1, bottom - top);

    const isVisible = !(right < 0 || left > plotW || bottom < 0 || top > plotH);
    if (!isVisible) {{
      measureBox.style.display = 'none';
      measureInfo.style.display = 'none';
      return;
    }}

    const diff = measureP2.price - measureP1.price;
    const pct = measureP1.price !== 0 ? (diff / measureP1.price) * 100 : 0;
    const isUp = diff >= 0;
    const cls = isUp ? 'up' : 'dn';
    const sign = isUp ? '+' : '';
    const barCount = Math.abs(Math.round(measureP2.logical) - Math.round(measureP1.logical));
    const barWord = barCount === 1 ? 'bar' : 'bars';
    const durStr = formatDuration(barCount, currentTf);

    measureBox.className = cls;
    measureBox.style.display = 'block';
    measureBox.style.left = `${{left}}px`;
    measureBox.style.top = `${{top}}px`;
    measureBox.style.width = `${{width}}px`;
    measureBox.style.height = `${{height}}px`;

    measureInfo.className = cls;
    measureInfo.innerHTML =
      `${{formatSignedPrice(diff, measureP1.price)}} (${{sign}}${{pct.toFixed(2)}}%)<br>` +
      `${{barCount}} ${{barWord}}, ${{durStr}}`;
    measureInfo.style.display = 'block';

    const infoW = measureInfo.offsetWidth || 130;
    const infoH = measureInfo.offsetHeight || 42;
    const visLeft = Math.max(0, left);
    const visRight = Math.min(plotW, right);
    const centerX = (visLeft + visRight) / 2;
    let infoLeft = centerX - infoW / 2;
    infoLeft = Math.max(8, Math.min(plotW - infoW - 8, infoLeft));

    let infoTop = isUp ? (top - infoH - 8) : (bottom + 8);
    if (infoTop < 8) infoTop = Math.min(plotH - infoH - 8, bottom + 8);
    if (infoTop + infoH > plotH - 8) infoTop = Math.max(8, top - infoH - 8);

    measureInfo.style.left = `${{infoLeft}}px`;
    measureInfo.style.top = `${{infoTop}}px`;
  }}

  function coordsToChartPoint(clientX, clientY) {{
    const rect = chartWrap.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    const {{ plotW, plotH }} = getPlotBounds();
    if (x < 0 || x > plotW || y < 0 || y > plotH) return null;

    const rawLogical = chart.timeScale().coordinateToLogical(x);
    const price = candleSeries.coordinateToPrice(y);
    if (rawLogical === null || price === null || isNaN(rawLogical) || isNaN(price)) return null;
    return {{ logical: Math.round(rawLogical), price, x, y }};
  }}

  chartWrap.addEventListener('mousedown', (e) => {{
    if (e.button !== 0) return;
    const rect = chartWrap.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    const {{ plotW, plotH }} = getPlotBounds();
    if (x < 0 || x > plotW || y < 0 || y > plotH) return;

    measureDownPos = {{ x, y, shiftKey: e.shiftKey }};

    // Prevent chart drag when placing Point 2 or starting with Shift+Click
    if (measureState === 'drawing' || e.shiftKey) {{
      e.stopPropagation();
      e.preventDefault();
    }}
  }}, true);

  window.addEventListener('mousemove', (e) => {{
    if (measureState !== 'drawing' || !measureP1) return;
    const pt = coordsToChartPoint(e.clientX, e.clientY);
    if (!pt) return;
    measureP2 = {{ logical: pt.logical, price: pt.price }};
    renderMeasureOverlay(true);
  }});

  window.addEventListener('mouseup', (e) => {{
    if (e.button !== 0 || !measureDownPos) return;
    const rect = chartWrap.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    const dist = Math.hypot(x - measureDownPos.x, y - measureDownPos.y);
    const wasShift = measureDownPos.shiftKey || e.shiftKey;
    measureDownPos = null;

    if (dist >= 5) return; // Normal chart pan/drag — do not trigger measure click

    const pt = coordsToChartPoint(e.clientX, e.clientY);
    if (!pt) return;

    if (measureState === 'drawing') {{
      measureP2 = {{ logical: pt.logical, price: pt.price }};
      measureState = 'locked';
      updateMeasureBtnUI();
      renderMeasureOverlay(true);
      startMeasureSyncLoop();
    }} else if (measureToolArmed || wasShift) {{
      measureP1 = {{ logical: pt.logical, price: pt.price }};
      measureP2 = {{ logical: pt.logical, price: pt.price }};
      measureState = 'drawing';
      updateMeasureBtnUI();
      renderMeasureOverlay(true);
      startMeasureSyncLoop();
    }}
  }});

  chart.timeScale().subscribeVisibleLogicalRangeChange(() => {{
    if (measureState !== 'idle') {{
      renderMeasureOverlay(true);
      requestAnimationFrame(() => renderMeasureOverlay(true));
    }}
  }});

  measureBtn.onclick = () => {{
    if (measureToolArmed) {{
      clearMeasure(true);
    }} else {{
      measureToolArmed = true;
      if (measureState !== 'idle') {{
        measureState = 'idle';
        measureP1 = null;
        measureP2 = null;
        hideMeasureOverlay();
      }}
      updateMeasureBtnUI();
    }}
  }};

  window.addEventListener('keydown', (e) => {{
    if (e.key === 'Escape') {{
      if (measureState !== 'idle' || measureToolArmed) {{
        clearMeasure(true);
      }}
    }}
  }});

  // ---------- Main Chart Render ----------
  function render() {{
    const list = dailyRankings[currentMode] || [];
    dateSelect.value = currentMode;
    document.getElementById('liveBtn').classList.toggle('active', currentMode === "LIVE");
    tfH4Btn.classList.toggle('active', currentTf === "H4");
    tfH1Btn.classList.toggle('active', currentTf === "H1");

    // Clear active measurement box on symbol/date/timeframe switch
    clearMeasure(false);

    const tabs = document.getElementById('tabs');
    tabs.innerHTML = '';

    if (!list.length) {{
      document.getElementById('meta').innerText = "No ACTIVE or BREAKOUT TrendPulse pairs on this date.";
      document.getElementById('resultsBadges').innerHTML = '';
      activePairName = "";
      activeBarMap.clear();
      activeDefaultBar = null;
      renderOhlcLegend(null);
      return;
    }}
    if (currentIdx >= list.length) currentIdx = 0;

    list.forEach((it, idx) => {{
      const b = document.createElement('button');
      b.className = 'btn' + (idx === currentIdx ? ' active' : '');
      const tag = it.state === "BREAKOUT" ? " \U0001f680" : "";
      b.innerText = `#${{it.rank}} ${{it.pair}}${{tag}}`;
      b.onclick = () => {{ currentIdx = idx; render(); }};
      tabs.appendChild(b);
    }});

    const item = list[currentIdx];
    const raw = chartData[item.pair];
    activePairName = item.pair;
    activeBarMap = new Map();
    activeDefaultBar = null;

    if (currentTf === "H4") {{
      const candles = [], fLine = [], sLine = [];
      let sigIdx = -1;

      raw.bars.forEach((b, i) => {{
        const [t, o, h, l, c, ef, es, dir, st] = b;
        const isSig = (t === item.ist_unix && currentMode !== "LIVE");
        if (t === item.ist_unix) sigIdx = i;
        const bull = c >= o;
        candles.push({{
          time: t, open: o, high: h, low: l, close: c,
          color: isSig ? '#FFD700' : (bull ? '#FFFFFF' : '#4285F4'),
          wickColor: isSig ? '#FFD700' : (bull ? '#FFFFFF' : '#4285F4'),
          borderColor: isSig ? '#FFD700' : (bull ? '#FFFFFF' : '#4285F4')
        }});
        fLine.push({{ time: t, value: ef }});
        sLine.push({{ time: t, value: es }});
        activeBarMap.set(t, {{ time: t, open: o, high: h, low: l, close: c, ef, es }});
      }});

      const markers = raw.pivots.map(p => ({{
        time: p[0],
        position: p[1] === 1 ? 'aboveBar' : 'belowBar',
        color: p[1] === 1 ? '#009688' : '#F44336',
        shape: p[1] === 1 ? 'arrowUp' : 'arrowDown',
        text: ''
      }}));
      if (currentMode !== "LIVE") {{
        markers.push({{
          time: item.ist_unix, position: 'aboveBar', color: '#FFD700',
          shape: 'arrowDown', text: `#${{item.rank}} (${{item.score}})`
        }});
      }}
      markers.sort((a, b) => a.time - b.time);

      candleSeries.setData(candles);
      candleSeries.setMarkers(markers);
      fastEma.applyOptions({{ visible: true }});
      slowEma.applyOptions({{ visible: true }});
      fastEma.setData(fLine);
      slowEma.setData(sLine);

      if (candles.length > 0) {{
        const defT = (currentMode !== "LIVE" && sigIdx !== -1) ? candles[sigIdx].time : candles[candles.length - 1].time;
        activeDefaultBar = activeBarMap.get(defT) || null;
      }}

      if (currentMode === "LIVE" || sigIdx === -1) {{
        const n = candles.length;
        if (n > 110) chart.timeScale().setVisibleRange({{ from: candles[n-110].time, to: candles[n-1].time }});
        else chart.timeScale().fitContent();
      }} else {{
        chart.timeScale().setVisibleRange({{
          from: candles[Math.max(0, sigIdx - 60)].time,
          to: candles[Math.min(candles.length - 1, sigIdx + 25)].time
        }});
      }}
    }} else {{
      // H1 View: 1H candles, hide H4 EMAs/fractals, highlight selected date's 07:30 IST entry candle
      const h1Bars = raw.h1 || [];
      const candles = [];
      let entryIdx = -1;
      let exitIdx = -1;

      if (h1Bars.length > 0) {{
        let startUnix = null;
        let endUnix = null;
        if (currentMode !== "LIVE") {{
          const [yy, mm, dd] = currentMode.split('-').map(Number);
          const dayStartUnix = Math.floor(Date.UTC(yy, mm - 1, dd, 0, 0, 0) / 1000);
          startUnix = (TARGET_IST_HOUR !== null)
            ? (dayStartUnix + TARGET_IST_HOUR * 3600 + TARGET_IST_MINUTE * 60)
            : (item.ist_unix + 4 * 3600);
          endUnix = dayStartUnix + BACKTEST_EXIT_IST_HOUR * 3600;
        }} else if (TARGET_IST_HOUR !== null) {{
          const lastT = h1Bars[h1Bars.length - 1][0];
          const dObj = new Date(lastT * 1000);
          const dayStartUnix = Math.floor(Date.UTC(dObj.getUTCFullYear(), dObj.getUTCMonth(), dObj.getUTCDate(), 0, 0, 0) / 1000);
          startUnix = dayStartUnix + TARGET_IST_HOUR * 3600 + TARGET_IST_MINUTE * 60;
          endUnix = dayStartUnix + BACKTEST_EXIT_IST_HOUR * 3600;
        }}

        if (startUnix !== null && endUnix !== null) {{
          for (let i = 0; i < h1Bars.length; i++) {{
            const t = h1Bars[i][0];
            if (t >= startUnix && t < endUnix) {{
              if (entryIdx === -1) entryIdx = i;
              exitIdx = i;
            }}
          }}
        }}

        h1Bars.forEach((b, i) => {{
          const [t, o, h, l, c] = b;
          const isEntry = (i === entryIdx);
          const bull = c >= o;
          candles.push({{
            time: t, open: o, high: h, low: l, close: c,
            color: isEntry ? '#FFD700' : (bull ? '#FFFFFF' : '#4285F4'),
            wickColor: isEntry ? '#FFD700' : (bull ? '#FFFFFF' : '#4285F4'),
            borderColor: isEntry ? '#FFD700' : (bull ? '#FFFFFF' : '#4285F4')
          }});
          activeBarMap.set(t, {{ time: t, open: o, high: h, low: l, close: c }});
        }});
      }}

      const markers = [];
      if (entryIdx !== -1) {{
        const hh = String(TARGET_IST_HOUR !== null ? TARGET_IST_HOUR : 7).padStart(2, '0');
        const mm = String(TARGET_IST_MINUTE !== null ? TARGET_IST_MINUTE : 30).padStart(2, '0');
        markers.push({{
          time: h1Bars[entryIdx][0],
          position: 'aboveBar',
          color: '#FFD700',
          shape: 'arrowDown',
          text: currentMode !== "LIVE" ? `#${{item.rank}} ${{hh}}:${{mm}} Entry` : `${{hh}}:${{mm}} IST`
        }});
      }}

      fastEma.setData([]);
      slowEma.setData([]);
      fastEma.applyOptions({{ visible: false }});
      slowEma.applyOptions({{ visible: false }});
      candleSeries.setData(candles);
      candleSeries.setMarkers(markers);

      if (candles.length > 0) {{
        const defT = (currentMode !== "LIVE" && entryIdx !== -1) ? candles[entryIdx].time : candles[candles.length - 1].time;
        activeDefaultBar = activeBarMap.get(defT) || null;
      }}

      if (currentMode !== "LIVE" && entryIdx !== -1) {{
        const lastIdx = exitIdx !== -1 ? exitIdx : entryIdx;
        const fromIdx = Math.max(0, entryIdx - 8);
        const toIdx = Math.min(candles.length - 1, lastIdx + 6);
        if (fromIdx < toIdx) {{
          chart.timeScale().setVisibleRange({{ from: candles[fromIdx].time, to: candles[toIdx].time }});
        }} else {{
          chart.timeScale().fitContent();
        }}
      }} else {{
        const n = candles.length;
        if (n > 96) chart.timeScale().setVisibleRange({{ from: candles[n - 96].time, to: candles[n - 1].time }});
        else if (n > 0) chart.timeScale().fitContent();
      }}
    }}

    renderOhlcLegend(activeDefaultBar);

    const badge = document.getElementById('stateBadge');
    badge.innerText = item.state === "BREAKOUT" ? "\U0001f680 RE-ACTIVATED BREAKOUT" : "\u2705 ACTIVE TREND";
    badge.className = 'badge ' + (item.state === "BREAKOUT" ? 'b-breakout' : 'b-active');

    // Show win/loss results for ALL top 5 pairs in the subbar
    const rbDiv = document.getElementById('resultsBadges');
    rbDiv.innerHTML = '';
    if (currentMode !== "LIVE") {{
      let wins = 0; let total = 0;
      list.forEach(it => {{
        if (it.result) {{
          total++;
          const isWin = it.result.includes('WIN');
          if (isWin) wins++;
          const sp = document.createElement('span');
          sp.className = 'badge ' + (isWin ? 'b-win' : 'b-loss');
          sp.innerText = `#${{it.rank}} ${{it.pair}} ${{isWin ? '\u2705' : '\u274c'}}`;
          rbDiv.appendChild(sp);
        }}
      }});
      if (total > 0) {{
        const summary = document.createElement('span');
        summary.style.cssText = 'color:#8a919e;font-size:12px;margin-left:8px;font-weight:600;';
        summary.innerText = `(${{wins}}/${{total}} wins)`;
        rbDiv.appendChild(summary);
      }}
    }}

    document.getElementById('meta').innerText =
      `#${{item.rank}} ${{item.pair}} (${{item.category}}) | H4: ${{item.dir}} | Score: ${{item.score}} [Slope: ${{item.slope}} | Struct: ${{item.struct}} | Dur: ${{item.dur}} | Bonus: +${{item.bonus}}] | Strength: ${{item.strength}} | Bar: ${{item.ist_bar}}`;
  }}

  tfH4Btn.onclick = () => {{ if (currentTf !== "H4") {{ currentTf = "H4"; render(); }} }};
  tfH1Btn.onclick = () => {{ if (currentTf !== "H1") {{ currentTf = "H1"; render(); }} }};
  dateSelect.onchange = (e) => {{ currentMode = e.target.value; currentIdx = 0; render(); }};
  document.getElementById('liveBtn').onclick = () => {{ currentMode = "LIVE"; currentIdx = 0; render(); }};
  document.getElementById('prevBtn').onclick = () => {{
    if (currentMode === "LIVE") currentMode = validDates[validDates.length - 1];
    else {{ const i = validDates.indexOf(currentMode); if (i > 0) currentMode = validDates[i - 1]; }}
    currentIdx = 0; render();
  }};
  document.getElementById('nextBtn').onclick = () => {{
    if (currentMode !== "LIVE") {{
      const i = validDates.indexOf(currentMode);
      currentMode = (i >= 0 && i < validDates.length - 1) ? validDates[i + 1] : "LIVE";
      currentIdx = 0; render();
    }}
  }};

  render();
  syncOverlayBounds();

  window.addEventListener('resize', () => {{
    chart.resize(chartWrap.clientWidth, chartWrap.clientHeight);
    syncOverlayBounds();
    if (measureState !== 'idle') renderMeasureOverlay(true);
  }});
</script>
</body>
</html>"""

with open("trendpulse_viewer.html", "w", encoding="utf-8") as f:
    f.write(html_content)
print("\u2713 Saved interactive chart reviewer to 'trendpulse_viewer.html'")

# Auto-download if running inside Google Colab
try:
    from google.colab import files
    files.download("trendpulse_viewer.html")
    files.download("trendpulse_review_sheet.csv")
except ImportError:
    pass
