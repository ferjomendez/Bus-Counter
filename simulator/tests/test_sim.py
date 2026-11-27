"""Garantias de los perfiles del simulador de las que depende la demo."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from simulator import sim  # noqa: E402
from simulator.sim import SimBus  # noqa: E402


def run_stops(profile, capacity, start, stops=300):
    random.seed(1)
    b = SimBus("B99", "x", "big", "UAI-Grecia", profile, capacity, cfg={})
    b.count = start
    seen = []
    for _ in range(stops):
        b.plan_stop(0.0)
        while b.planned:
            b.passenger(b.planned.popleft()[1], publish=False)
            seen.append(b.count)
    return b, seen


def test_bus_con_pocas_personas_nunca_supera_15():
    _, seen = run_stops("low", 50, 6)
    assert max(seen) <= 15


def test_bus_lleno_no_baja_del_90_por_ciento_ni_supera_capacidad():
    _, seen = run_stops("full", 25, 24)
    assert min(seen) >= 23 and max(seen) <= 25


def test_bus_normal_respeta_capacidad_y_seq_crece():
    b, seen = run_stops("normal", 50, 20)
    assert 0 <= min(seen) and max(seen) <= 50
    assert b.seq == b.in_total + b.out_total  # un seq por cada paso


def test_epoch_va_en_eventos_y_se_guarda(tmp_path, monkeypatch):
    monkeypatch.setattr(sim, "STATE_FILE", tmp_path / "state.json")
    b = sim.SimBus("B01", "x", "big", "UAI-Grecia", "normal", 50, {}, epoch=7)
    b.passenger("in")                        # sin conexion: queda en cola
    assert b.pending[0]["epoch"] == 7
    sim.save_state([b])
    assert sim.load_state()["B01"]["epoch"] == 7
    assert 1 <= sim.new_epoch() <= 2**32 - 1


def test_epoch_se_guarda_antes_de_conectar_y_solo_cambia_sin_estado(tmp_path, monkeypatch):
    monkeypatch.setattr(sim, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(sim, "ROOT", tmp_path)
    (tmp_path / "broker" / "certs").mkdir(parents=True)
    (tmp_path / "broker" / "certs" / "ca.crt").write_text("x")
    monkeypatch.setattr(sim, "read_env", lambda: {"BUS_IDS": "B01"})
    monkeypatch.setattr(sim, "fetch_capacities", lambda _s: {"big": {"capacity": 50}, "small": {"capacity": 25}})
    seen = []   # (epoch del bus, epoch en disco) al momento de conectar
    monkeypatch.setattr(SimBus, "connect", lambda b: seen.append(
        (b.epoch, sim.load_state().get(b.bus_id, {}).get("epoch"))))

    def stop(_s):
        raise KeyboardInterrupt

    monkeypatch.setattr(sim.time, "sleep", stop)    # corta el bucle en la primera vuelta

    def run(*extra):
        assert sim.main(["--buses", "1", "--no-configure", *extra]) == 0
        epoch, saved = seen[-1]
        assert saved == epoch
        return epoch

    first = run()
    assert run() == first                           # estado cargado: se mantiene
    assert run("--reset-state") != first            # sin cargar estado: uno nuevo
    sim.STATE_FILE.write_text('{"B01": {"seq": 3, "count": 1, "in": 2, "out": 1}}', encoding="utf-8")
    upgraded = run()                                # estado antiguo sin epoch
    assert run() == upgraded
