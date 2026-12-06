from moulding_sim.config import SCENARIOS
from moulding_sim.dashboard import WEEK, RecordingFactory, coalesce
from moulding_sim.model import Factory
from moulding_sim.policies import RulePM

SHORT = SCENARIOS["base"].with_(warmup=1 * WEEK, horizon=3 * WEEK, drain=1 * WEEK)


def test_recording_does_not_change_kpis():
    assert RecordingFactory(SHORT, RulePM(), 4).run() == Factory(SHORT, RulePM(), 4).run()


def test_press_timeline_covers_kpi_window_without_gaps():
    f = RecordingFactory(SHORT, RulePM(), 4)
    f.run()
    w0, w1 = SHORT.warmup, SHORT.horizon
    for m in f.stations["moulding"].machines:
        ivs = coalesce(f.timeline[m.name], w0, w1)
        assert ivs[0][0] == w0 and ivs[-1][1] == w1
        assert all(abs(a[1] - b[0]) < 1e-9 for a, b in zip(ivs, ivs[1:]))
