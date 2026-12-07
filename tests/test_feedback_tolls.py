from tdmcalib import feedback_tolls as f


def test_round5_matches_tdm_rule():
    # ones digit D: < 2.5 down to 0, 2.5-7.5 to 5, >= 7.5 up to 10
    assert f._round5(52.0) == 50
    assert f._round5(52.6) == 55  # 53 -> 55
    assert f._round5(57.4) == 55
    assert f._round5(57.6) == 60  # 58 -> 60
    assert f._round5(25.0) == 25


def test_toll_curve_limits_and_midpoint():
    assert f.toll(48, 25, 200) == f._round5(25 + 175 / 2)  # half the range at 48 mph
    assert f.toll(80, 25, 200) == 25                      # fast: minimum
    assert f.toll(10, 25, 300) == 300                     # slow: maximum
    assert f.toll(0, 25, 200) == 200                      # no time recorded: the TDM's speed 0
