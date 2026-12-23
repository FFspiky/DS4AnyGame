from dsany.driving import DrivingEffects
from dsany.protocol import OFF


def vehicle(**kw):
    return {"id": "car", "rpm": 800, "max_rpm": 7000, "speed": 0, "gear": 1, "vz": 0, **kw}


def test_idle_and_coasting_are_silent():
    d = DrivingEffects()
    v = vehicle()
    d.accept(v, 1)
    fx = d.render(v, {}, 1)
    assert fx.amplitude_l == fx.amplitude_r == 0
    v = vehicle(speed=20, rpm=3000)
    d.accept(v, 2)
    fx = d.render(v, {}, 2)
    assert fx.amplitude_l == fx.amplitude_r == 0


def test_shift_is_short_and_does_not_repeat():
    d = DrivingEffects()
    d.accept(vehicle(gear=2, speed=10), 1)
    v = vehicle(gear=3, speed=10)
    d.accept(v, 1.02)
    assert d.render(v, {}, 1.02).amplitude_r > 0
    d.accept(v, 1.12)
    assert d.render(v, {}, 1.2).amplitude_r == 0


def test_bump_fades_and_discontinuity_is_ignored():
    d = DrivingEffects()
    d.accept(vehicle(speed=10), 1)
    v = vehicle(speed=10, vz=0.5)
    d.accept(v, 1.02)
    assert d.render(v, {}, 1.02).amplitude_l > 0
    d.accept(v, 1.12)
    assert d.render(v, {}, 1.12).amplitude_l < 0.05
    v = vehicle(speed=200, vz=100)
    d.accept(v, 5)
    assert d.render(v, {}, 5).amplitude_l == 0


def test_airborne_releases_pedals():
    d = DrivingEffects()
    v = vehicle(in_air=True)
    d.accept(v, 1)
    f = d.render(v, {"r2": 255}, 1)
    assert f.left == f.right == OFF
