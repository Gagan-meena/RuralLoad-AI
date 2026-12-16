"""Step S1: SQLite app database (backend/db/) - created, seeded, two roles, data survives a reopen."""
import json
from datetime import datetime

from sqlmodel import select

from db.models import LoadRequest, User, Vehicle
from db.seed import counts, seed
from db.session import init_db, make_engine, session

NOW = datetime(2026, 12, 27, 8, 10)   # fixed clock: ready times start 08:30


def fresh(tmp_path):
    return make_engine(tmp_path / "app.db")


def test_db_created_and_seeded(tmp_path):
    engine = fresh(tmp_path)
    init_db(engine)
    assert (tmp_path / "app.db").exists()
    out = seed(engine, today=NOW)
    assert out == {"users": 14, "farmers": 8, "riders": 9, "both_roles": 3, "vehicles": 9,
                   "load_requests": 12, "open_loads": 12, "ride_offers": 0, "ratings": 0}
    with session(engine) as db:
        users = db.exec(select(User)).all()
        loads = db.exec(select(LoadRequest)).all()
        assert all(u.is_synthetic for u in users) and all(x.is_synthetic for x in loads)
        assert sorted(u.phone for u in users) == [f"90000000{i:02d}" for i in range(1, 15)]
        assert len({u.name for u in users}) == 14                       # names unambiguous on a login list
        assert min(x.ready_at for x in loads) == datetime(2026, 12, 27, 8, 30)
        for x in loads:                                                  # price from the pricing code
            b = json.loads(x.breakdown_json)
            assert x.price_rs == b["price_rs"] == b["solo_price_rs"] and x.price_rs > 0
            assert b["fuel_rs"] + b["driver_time_rs"] + b["wear_rs"] == b["base_rs"]
            assert b["base_rs"] + b["platform_fee_rs"] == b["price_rs"]
    assert seed(engine, today=NOW) is None                               # only if the DB is empty


def test_user_with_both_roles_owns_a_vehicle(tmp_path):
    engine = fresh(tmp_path)
    seed(engine, today=NOW)
    with session(engine) as db:
        both = [u for u in db.exec(select(User)).all() if u.has_role("farmer") and u.has_role("rider")]
        assert len(both) == 3
        for u in both:
            assert u.role_list() == ["farmer", "rider"]
            assert db.exec(select(Vehicle).where(Vehicle.owner_id == u.id)).first() is not None
        riders = [u for u in db.exec(select(User)).all() if u.roles == "rider"]
        assert len(riders) == 6
        assert all(db.exec(select(Vehicle).where(Vehicle.owner_id == u.id)).first() for u in riders)


def test_data_survives_reopening_the_db(tmp_path):
    engine = fresh(tmp_path)
    seed(engine, today=NOW)
    with session(engine) as db:
        db.add(User(name="Test Kisan", phone="9000000099", village_id="v144227", roles="farmer"))
        db.commit()
    before = counts(engine)
    engine.dispose()                                                     # like a restart / --reload
    again = make_engine(tmp_path / "app.db")
    init_db(again)                                                       # startup on an existing file: no reset
    assert counts(again) == before and before["users"] == 15
    with session(again) as db:
        assert db.exec(select(User).where(User.phone == "9000000099")).one().name == "Test Kisan"


def test_api_startup_creates_the_db(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    path = tmp_path / "startup.db"
    monkeypatch.setenv("RURALLOAD_DB", str(path))
    with TestClient(app) as c:                                           # runs the lifespan (startup)
        assert c.get("/health").status_code == 200
    assert path.exists()
    with session(make_engine(path)) as db:
        assert db.exec(select(User)).all() == []                         # tables there, empty until seeded


def test_seeded_ready_times_are_daytime_and_ahead():
    from db.seed import plan
    evening = plan(datetime(2026, 12, 26, 21, 5))["loads"]
    assert evening[0]["ready_at"] == datetime(2026, 12, 27, 6, 0)        # not at night
    morning = plan(datetime(2026, 12, 27, 7, 40))["loads"]
    assert morning[0]["ready_at"] == datetime(2026, 12, 27, 8, 0)        # next half hour, never in the past
    assert all(6 <= x["ready_at"].hour < 24 for x in morning)
