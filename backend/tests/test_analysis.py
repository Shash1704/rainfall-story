"""Known-answer tests for the analysis core. Series are SYNTHETIC unless loaded
from a REFERENCE fixture."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from rainfall.analysis import climatology, composites, consensus, etccdi, gev, onset, spi, trend

FIX = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------- Mann-Kendall / Sen
def test_mk_hand_computed_monotone() -> None:
    r = trend.mann_kendall_sen([1, 2, 3, 4, 5])
    # S = 10, Var = 5*4*15/18 = 16.6667, Z = (10-1)/sqrt(16.6667) = 2.20454
    assert r.s == 10 and r.var_s == pytest.approx(16.6666667)
    assert r.z == pytest.approx(2.2045407, rel=1e-6)
    assert r.p_value == pytest.approx(0.0274878, rel=1e-4)
    assert r.slope == 1.0 and r.intercept == 1.0 and r.tau == 1.0


def test_mk_hand_computed_with_ties() -> None:
    r = trend.mann_kendall_sen([1, 2, 2, 3])
    # pairs: 5 positive, 1 tie -> S = 5; Var = (4*3*13 - 2*1*9)/18 = 7.6667
    assert r.s == 5 and r.var_s == pytest.approx(138 / 18)
    assert r.z == pytest.approx(4 / np.sqrt(138 / 18))
    assert r.p_value == pytest.approx(0.148556, rel=1e-4)


def test_mk_matches_pymannkendall() -> None:
    import pymannkendall as mk

    y = np.random.default_rng(3).normal(0, 1, 60) + 0.03 * np.arange(60)
    ours = trend.mann_kendall_sen(y)
    ref = mk.original_test(y)
    assert ours.s == ref.s and ours.var_s == pytest.approx(ref.var_s)
    assert ours.z == pytest.approx(ref.z) and ours.p_value == pytest.approx(ref.p)
    assert ours.slope == pytest.approx(ref.slope) and ours.intercept == pytest.approx(ref.intercept)
    assert ours.slope_ci[0] < ours.slope < ours.slope_ci[1]


def test_sen_uses_time_and_handles_gaps() -> None:
    t = np.array([2000, 2001, 2002, 2005, 2006, 2010])
    y = 3.0 * (t - 2000) + 7
    y_gap = y.astype(float)
    y_gap[2] = np.nan
    r = trend.mann_kendall_sen(y_gap, t)
    assert r.slope == pytest.approx(3.0) and r.n == 5
    assert r.intercept == pytest.approx(7 - 3.0 * 2000)


def test_benjamini_hochberg_known_set() -> None:
    p = np.array([0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205, np.nan])
    # q = 0.05, m = 8 finite: thresholds 0.00625, 0.0125, 0.01875, 0.025, ...
    rej = trend.benjamini_hochberg(p, q=0.05)
    assert rej.tolist() == [True, True, False, False, False, False, False, False, False]
    rej10 = trend.benjamini_hochberg(p, q=0.10)
    # thresholds 0.0125 .. 0.1: largest k with p_(k) <= 0.1k/8 is k=7 (0.074 <= 0.0875)
    assert rej10.sum() == 7 and not rej10[7] and not rej10[8]


# ---------------------------------------------------------------- ETCCDI
def _daily(values: list[float], start: str = "2001-01-01") -> xr.DataArray:
    t = pd.date_range(start, periods=len(values), freq="D")
    return xr.DataArray(np.array(values, dtype=float), dims=("time",), coords={"time": t})


def test_etccdi_hand_computed_year() -> None:
    x = np.zeros(365)
    x[[10, 11, 12]] = [5.0, 20.0, 1.0]  # 3 wet days in a row
    x[100] = 0.5  # not a wet day (< 1 mm)
    x[200:205] = [10, 10, 10, 10, 10]  # 5 wet days, Rx5day = 50
    ds = etccdi.annual_indices(_daily(list(x)), base=(2001, 2001))
    r = {k: float(ds[k].sel(year=2001)) for k in etccdi.INDICES}
    assert r["PRCPTOT"] == 76.0  # 26 + 50 (0.5 excluded)
    assert r["Rx1day"] == 20.0
    assert r["Rx5day"] == 50.0
    assert r["SDII"] == pytest.approx(76.0 / 8)
    assert r["CWD"] == 5.0
    assert r["CDD"] == 187  # longest dry spell: days 13..199 (the 0.5 mm day is dry)
    # Wet-day 95th percentile of {5,20,1,10,10,10,10,10} (linear interpolation)
    p95 = np.percentile([5, 20, 1, 10, 10, 10, 10, 10], 95)
    assert r["R95p"] == (20.0 if p95 < 20 else 0.0)


def test_etccdi_incomplete_year_is_nan() -> None:
    x = [2.0] * 365
    x[50] = np.nan
    ds = etccdi.annual_indices(_daily(x), base=(2001, 2001))
    assert np.isnan(float(ds["Rx1day"].sel(year=2001)))


# ---------------------------------------------------------------- SPI
def test_spi_matches_climate_indices() -> None:
    from climate_indices import compute
    from climate_indices.drought import indices

    rng = np.random.default_rng(7)
    years = 40
    clim = np.array([5, 8, 15, 30, 60, 180, 280, 250, 170, 80, 20, 8], dtype=float)
    x = rng.gamma(2.0, 1.0, size=(years, 12)) * clim / 2.0
    x[rng.random((years, 12)) < 0.08] = 0.0  # some dry months
    flat = x.ravel()
    for scale in (1, 3, 6):
        ours = spi.spi(flat, scale, start_year=1981, calibration=(1991, 2020))
        ref = indices.spi(
            flat, scale, indices.Distribution.gamma, 1981, 1991, 2020, compute.Periodicity.monthly
        )
        ok = np.isfinite(ref)
        assert np.isfinite(ours[ok]).all()
        np.testing.assert_allclose(ours[ok], ref[ok], atol=1e-3)


def test_spi_preserves_rank_within_month() -> None:
    x = np.random.default_rng(11).gamma(2.0, 50.0, size=30 * 12)
    s = spi.spi(x, 1, start_year=1991, calibration=(1991, 2020))
    for m in range(12):
        assert (np.argsort(x[m::12]) == np.argsort(s[m::12])).all()


def test_accumulate() -> None:
    a = spi.accumulate([1, 2, 3, np.nan, 5], 2)
    assert np.isnan(a[0]) and a[1] == 3 and a[2] == 5 and np.isnan(a[3]) and np.isnan(a[4])


# ---------------------------------------------------------------- GEV
def _portpirie() -> np.ndarray:
    df = pd.read_csv(FIX / "REFERENCE_portpirie.csv", comment="#")
    return df["SeaLevel"].to_numpy()


def test_gev_reproduces_coles_port_pirie() -> None:
    f = gev.fit_gev(_portpirie())
    assert f.mu == pytest.approx(3.87, abs=0.005)
    assert f.sigma == pytest.approx(0.198, abs=0.0005)
    assert f.xi == pytest.approx(-0.050, abs=0.0005)
    assert f.return_level(10) == pytest.approx(4.30, abs=0.005)
    assert f.return_level(100) == pytest.approx(4.69, abs=0.005)


def test_lmoment_estimates_match_lmoments3() -> None:
    import lmoments3.distr as ld

    x = _portpirie()
    mu, sigma, xi = gev.lmoment_estimates(x)
    ref = ld.gev.lmom_fit(x)  # {'c': -xi... Hosking k}, 'loc', 'scale'
    assert mu == pytest.approx(ref["loc"], rel=1e-3)
    assert sigma == pytest.approx(ref["scale"], rel=1e-3)
    assert -xi == pytest.approx(ref["c"], abs=2e-3)


def test_return_level_ci_brackets_estimate() -> None:
    fit, rls = gev.return_levels(_portpirie(), periods=(10, 100), n_boot=200)
    for rl in rls:
        assert rl.ci[0] < rl.value < rl.ci[1] and rl.n_boot > 150
    assert fit.return_period(fit.return_level(50)) == pytest.approx(50, rel=1e-6)


# ---------------------------------------------------------------- Onset
def test_onset_withdrawal_step_series() -> None:
    x = np.full(365, 1.0)
    x[151:273] = 10.0  # wet from 1 Jun (doy 152) to 30 Sep (doy 273)
    rbar = x.mean()
    o, w = onset.onset_withdrawal_year(x, rbar)
    assert int(o) == 152 and int(w) == 273
    assert onset.doy_to_date(2001, 152) == "01 Jun"


def test_onset_nan_when_incomplete() -> None:
    x = np.full(365, 1.0)
    x[151:273] = 10.0
    x[5] = np.nan
    o, _ = onset.onset_withdrawal_year(x, x[np.isfinite(x)].mean())
    assert np.isnan(o)


# ---------------------------------------------------------------- Consensus
def test_agreement_hand_computed() -> None:
    a = consensus.agreement({"A": 1.0, "B": 0.9, "C": 0.2}, {"A": 900, "B": 1000, "C": 1100})
    # categories wet, wet, near normal -> 2/3; CV = std([900,1000,1100])/1000 = 0.08165
    assert a.category_agreement == pytest.approx(2 / 3)
    assert a.cv == pytest.approx(np.std([900, 1000, 1100]) / 1000)
    assert a.score == round(100 * (2 / 3) * (1 - a.cv)) == 61
    assert a.label == "moderate" and a.modal_category == "wet"


def test_agreement_grid_matches_scalar() -> None:
    z = np.array([[1.0, -1.0], [0.9, 0.0], [0.2, np.nan]])
    t = np.array([[900, 500], [1000, 600], [1100, np.nan]])
    g = consensus.agreement_grid(z, t)
    s0 = consensus.agreement({"A": 1.0, "B": 0.9, "C": 0.2}, {"A": 900, "B": 1000, "C": 1100})
    s1 = consensus.agreement({"A": -1.0, "B": 0.0}, {"A": 500, "B": 600})
    assert g["score"][0] == s0.score and g["score"][1] == s1.score
    assert consensus.agreement({"A": 1.0}, {"A": 1.0}).label == "insufficient sources"


# ---------------------------------------------------------------- Composites
def test_oni_episode_rule() -> None:
    df = pd.DataFrame(
        {
            "SEAS": composites.ONI_SEASONS * 2,
            "YR": [2000] * 12 + [2001] * 12,
            "ANOM": [0.6] * 5 + [0] * 7 + [0.7] * 4 + [0.0] + [-0.6] * 7,
        }
    )
    df["SEAS_IDX"] = list(range(12)) * 2
    ep = composites.oni_episodes(df).tolist()
    assert ep[:5] == [1] * 5 and ep[12:16] == [0] * 4 and ep[17:] == [-1] * 7


def test_permutation_composite_known_difference() -> None:
    v = np.array([10.0, 12, 11, 30, 31, 29])
    ph = np.array([False, False, False, True, True, True])
    r = composites.permutation_composite(v, ph, ~ph, n_perm=5000)
    assert float(r["difference"]) == pytest.approx(19.0)
    # exact two-sided p for full separation: 2 of C(6,3)=20 labelings -> 0.1
    assert float(r["p_value"]) == pytest.approx(0.1, abs=0.015)


def test_dmi_parser(tmp_path: Path) -> None:
    p = tmp_path / "dmi.txt"
    p.write_text(
        " 2000 2001\n2000 "
        + " ".join(["0.5"] * 12)
        + "\n2001 "
        + " ".join(["0.1"] * 5 + ["-9999.000"] * 7)
        + "\n-9999\nDMI\n"
    )
    s = composites.parse_dmi(p)
    assert len(s) == 17 and s.iloc[0] == 0.5
    assert composites.iod_phase_by_year(s) == {2000: "Positive IOD"}


# ---------------------------------------------------------------- Climatology
def test_seasonal_totals_and_anomalies() -> None:
    t = pd.date_range("1991-01-01", "2020-12-01", freq="MS")
    v = np.where(t.month.isin([6, 7, 8, 9]), 100.0, 10.0) + (t.year - 1991)
    da = xr.DataArray(v, dims=("time",), coords={"time": t})
    s = climatology.seasonal_totals(da, "JJAS")
    assert float(s.sel(year=1991)) == 400.0 and float(s.sel(year=2020)) == 400.0 + 4 * 29
    nrm = climatology.normal(s)
    assert float(nrm.mean) == pytest.approx(400 + 4 * 14.5)
    an = climatology.anomalies(s, nrm)
    assert float(an["pct_of_normal"].sel(year=2020)) == pytest.approx(100 * 516 / 458)


def test_rank_in_record() -> None:
    r = climatology.rank_in_record([1, 5, 3, 9, 7], 7)
    assert r == {"n_years": 5, "rank_wettest": 2, "rank_driest": 4, "percentile": 80.0}


def test_anomaly_matrix() -> None:
    t = pd.date_range("1991-01-01", "2021-12-01", freq="MS")
    v = np.where(t.year == 2021, 150.0, 100.0)
    m = climatology.anomaly_matrix(xr.DataArray(v, dims=("time",), coords={"time": t}))
    assert m.shape == (31, 12)
    assert float(m.sel(year=2021, month=7)) == pytest.approx(50.0)
    assert float(m.sel(year=2000, month=1)) == pytest.approx(0.0)
